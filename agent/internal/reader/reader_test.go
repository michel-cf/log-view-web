package reader

import (
	"archive/tar"
	"compress/gzip"
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"

	remoteproto "log-view-agent/proto"
)

func TestSanitizePath(t *testing.T) {
	tempDir, err := os.MkdirTemp("", "log-view-reader-test-*")
	if err != nil {
		t.Fatalf("failed to create temp dir: %v", err)
	}
	defer os.RemoveAll(tempDir)

	r, err := NewFileReader(tempDir)
	if err != nil {
		t.Fatalf("NewFileReader failed: %v", err)
	}

	validFile := filepath.Join(tempDir, "test.log")
	if err := os.WriteFile(validFile, []byte("hello\n"), 0644); err != nil {
		t.Fatalf("failed to write test file: %v", err)
	}

	// Valid path
	sanitized, err := r.SanitizePath("test.log")
	if err != nil {
		t.Errorf("SanitizePath failed for valid file: %v", err)
	}
	if filepath.Base(sanitized) != "test.log" {
		t.Errorf("unexpected sanitized path: %s", sanitized)
	}

	// Invalid traversal paths
	invalidCases := []string{
		"../passwd",
		"../../etc/passwd",
		"/etc/passwd",
		"sub/test.log",
		"sub\\test.log",
		"test.log\x00extra",
		"",
		".",
		"..",
	}

	for _, invalid := range invalidCases {
		_, err := r.SanitizePath(invalid)
		if err == nil {
			t.Errorf("expected error for invalid path %q, got nil", invalid)
		}
	}
}

func TestListFilesAndReadSnapshot(t *testing.T) {
	tempDir, err := os.MkdirTemp("", "log-view-list-test-*")
	if err != nil {
		t.Fatalf("failed to create temp dir: %v", err)
	}
	defer os.RemoveAll(tempDir)

	r, err := NewFileReader(tempDir)
	if err != nil {
		t.Fatalf("NewFileReader failed: %v", err)
	}

	// Write plain log
	plainLog := filepath.Join(tempDir, "app.log")
	plainContent := "line 1\nline 2\nline 3\nline 4\nline 5\n"
	if err := os.WriteFile(plainLog, []byte(plainContent), 0644); err != nil {
		t.Fatalf("failed to write app.log: %v", err)
	}

	// Write gzip log
	gzLog := filepath.Join(tempDir, "app.log.1.gz")
	gzFile, err := os.Create(gzLog)
	if err != nil {
		t.Fatalf("failed to create gz log: %v", err)
	}
	gzWriter := gzip.NewWriter(gzFile)
	_, _ = gzWriter.Write([]byte("gz line 1\ngz line 2\n"))
	_ = gzWriter.Close()
	gzFile.Close()

	// Write tar.gz log
	tarLog := filepath.Join(tempDir, "archived.tar.gz")
	tarFile, err := os.Create(tarLog)
	if err != nil {
		t.Fatalf("failed to create tar log: %v", err)
	}
	tarGzWriter := gzip.NewWriter(tarFile)
	tarWriter := tar.NewWriter(tarGzWriter)
	tarContent := []byte("tar line 1\ntar line 2\ntar line 3\n")
	_ = tarWriter.WriteHeader(&tar.Header{
		Name:     "archived.log",
		Mode:     0644,
		Size:     int64(len(tarContent)),
		Typeflag: tar.TypeReg,
	})
	_, _ = tarWriter.Write(tarContent)
	_ = tarWriter.Close()
	_ = tarGzWriter.Close()
	tarFile.Close()

	// Test ListFiles
	files, err := r.ListFiles("")
	if err != nil {
		t.Fatalf("ListFiles failed: %v", err)
	}
	if len(files) != 3 {
		t.Errorf("expected 3 files, got %d", len(files))
	}

	// Test ReadSnapshot on plain log with limit (head vs tail)
	snap, err := r.ReadSnapshot("app.log", 3, false)
	if err != nil {
		t.Fatalf("ReadSnapshot failed on app.log: %v", err)
	}
	if len(snap.Lines) != 3 {
		t.Errorf("expected 3 lines, got %d", len(snap.Lines))
	}
	if snap.Lines[0] != "line 1" || snap.Lines[2] != "line 3" {
		t.Errorf("unexpected head lines: %+v", snap.Lines)
	}
	if snap.TotalLines != 5 {
		t.Errorf("expected 5 total lines, got %d", snap.TotalLines)
	}
	if !snap.Truncated {
		t.Errorf("expected truncated to be true")
	}

	// Test ReadSnapshot with tail=true
	snapTail, err := r.ReadSnapshot("app.log", 3, true)
	if err != nil {
		t.Fatalf("ReadSnapshot with tail failed: %v", err)
	}
	if len(snapTail.Lines) != 3 || snapTail.Lines[0] != "line 3" || snapTail.Lines[2] != "line 5" {
		t.Errorf("unexpected tail snapshot content: %+v", snapTail)
	}

	// Test ReadSnapshot on gz log
	snapGz, err := r.ReadSnapshot("app.log.1.gz", 100, false)
	if err != nil {
		t.Fatalf("ReadSnapshot failed on gz: %v", err)
	}
	if len(snapGz.Lines) != 2 || snapGz.Lines[0] != "gz line 1" {
		t.Errorf("unexpected gz snapshot content: %+v", snapGz)
	}

	// Test ReadSnapshot on tar.gz log
	snapTar, err := r.ReadSnapshot("archived.tar.gz", 100, false)
	if err != nil {
		t.Fatalf("ReadSnapshot failed on tar.gz: %v", err)
	}
	if len(snapTar.Lines) != 3 || snapTar.Lines[0] != "tar line 1" {
		t.Errorf("unexpected tar.gz snapshot content: %+v", snapTar)
	}
}

func TestFollowLogAndRotation(t *testing.T) {
	tempDir, err := os.MkdirTemp("", "log-view-follow-test-*")
	if err != nil {
		t.Fatalf("failed to create temp dir: %v", err)
	}
	defer os.RemoveAll(tempDir)

	r, err := NewFileReader(tempDir)
	if err != nil {
		t.Fatalf("NewFileReader failed: %v", err)
	}

	logPath := filepath.Join(tempDir, "live.log")
	if err := os.WriteFile(logPath, []byte("initial line 1\n"), 0644); err != nil {
		t.Fatalf("failed to write initial line: %v", err)
	}

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	out := make(chan *remoteproto.LogChunkResponse, 100)

	errCh := make(chan error, 1)
	go func() {
		errCh <- r.FollowLog(ctx, "live.log", 0, 1000, out)
	}()

	// Read initial chunk
	select {
	case chunk := <-out:
		if len(chunk.Lines) != 1 || chunk.Lines[0] != "initial line 1" {
			t.Fatalf("unexpected initial chunk: %+v", chunk)
		}
	case <-time.After(2 * time.Second):
		t.Fatalf("timeout waiting for initial chunk")
	}

	// Append a line
	file, err := os.OpenFile(logPath, os.O_APPEND|os.O_WRONLY, 0644)
	if err != nil {
		t.Fatalf("failed to open live.log for append: %v", err)
	}
	_, _ = file.WriteString("appended line 2\n")
	file.Close()

	// Read appended chunk
	select {
	case chunk := <-out:
		if len(chunk.Lines) != 1 || chunk.Lines[0] != "appended line 2" {
			t.Fatalf("unexpected appended chunk: %+v", chunk)
		}
	case <-time.After(2 * time.Second):
		t.Fatalf("timeout waiting for appended chunk")
	}

	// Simulate log rotation (rename and recreate)
	rotatedPath := filepath.Join(tempDir, "live.log.1")
	_ = os.Rename(logPath, rotatedPath)
	time.Sleep(100 * time.Millisecond)

	if err := os.WriteFile(logPath, []byte("new file after rotation\n"), 0644); err != nil {
		t.Fatalf("failed to write recreated log: %v", err)
	}

	// Read chunk after rotation
	select {
	case chunk := <-out:
		if !chunk.GetReset_() {
			t.Errorf("expected reset = true after rotation, got false")
		}
		if len(chunk.Lines) != 1 || chunk.Lines[0] != "new file after rotation" {
			t.Fatalf("unexpected rotated chunk: %+v", chunk)
		}
	case <-time.After(3 * time.Second):
		t.Fatalf("timeout waiting for rotation chunk")
	}

	cancel()
	<-errCh
}
