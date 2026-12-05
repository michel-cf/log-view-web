package reader

import (
	"archive/tar"
	"bufio"
	"compress/gzip"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	remoteproto "log-view-agent/proto"
)

const (
	DefaultLineLimit     = 10000
	MaxLineLimit         = 1000000
	MaxDecompressedBytes = 256 * 1024 * 1024 // 256 MiB
)

var (
	ErrPermissionDenied = errors.New("permission denied: path traversal or invalid filename")
	ErrFileNotFound     = errors.New("file not found")
	ErrInvalidArchive   = errors.New("invalid or corrupt compressed archive")
)

type FileReader struct {
	baseDir string
	mu      sync.RWMutex
}

func NewFileReader(baseDir string) (*FileReader, error) {
	absBase, err := filepath.Abs(baseDir)
	if err != nil {
		return nil, fmt.Errorf("invalid base directory: %w", err)
	}
	info, err := os.Stat(absBase)
	if err != nil {
		if os.IsNotExist(err) {
			if err := os.MkdirAll(absBase, 0755); err != nil {
				return nil, fmt.Errorf("failed to create base directory: %w", err)
			}
		} else {
			return nil, fmt.Errorf("cannot access base directory: %w", err)
		}
	} else if !info.IsDir() {
		return nil, fmt.Errorf("base path %s is not a directory", absBase)
	}

	evalBase, err := filepath.EvalSymlinks(absBase)
	if err != nil {
		evalBase = absBase
	}

	return &FileReader{baseDir: evalBase}, nil
}

func (r *FileReader) BaseDir() string {
	r.mu.RLock()
	defer r.mu.RUnlock()
	return r.baseDir
}

// SanitizePath verifies the filename does not escape the baseDir and returns the resolved absolute path.
func (r *FileReader) SanitizePath(filename string) (string, error) {
	if filename == "" || filename == "." || filename == ".." {
		return "", ErrPermissionDenied
	}

	// Reject directory separators or null bytes in single-file lookup
	if strings.ContainsAny(filename, "/\\:\x00") || strings.HasPrefix(filename, "..") {
		return "", ErrPermissionDenied
	}

	r.mu.RLock()
	baseDir := r.baseDir
	r.mu.RUnlock()

	targetPath := filepath.Join(baseDir, filename)
	cleanPath := filepath.Clean(targetPath)

	rel, err := filepath.Rel(baseDir, cleanPath)
	if err != nil || strings.HasPrefix(rel, "..") || rel == "." || strings.Contains(rel, "..") {
		return "", ErrPermissionDenied
	}

	// If file exists, verify symlink resolution stays inside baseDir
	if evalPath, err := filepath.EvalSymlinks(cleanPath); err == nil {
		evalRel, err := filepath.Rel(baseDir, evalPath)
		if err != nil || strings.HasPrefix(evalRel, "..") {
			return "", ErrPermissionDenied
		}
	}

	return cleanPath, nil
}

func (r *FileReader) ListFiles(subpath string) ([]*remoteproto.FileInfo, error) {
	r.mu.RLock()
	baseDir := r.baseDir
	r.mu.RUnlock()

	targetDir := baseDir
	if subpath != "" {
		cleanSub := filepath.Clean(filepath.Join(baseDir, subpath))
		rel, err := filepath.Rel(baseDir, cleanSub)
		if err != nil || strings.HasPrefix(rel, "..") {
			return nil, ErrPermissionDenied
		}
		targetDir = cleanSub
	}

	entries, err := os.ReadDir(targetDir)
	if err != nil {
		return nil, err
	}

	var results []*remoteproto.FileInfo
	for _, entry := range entries {
		info, err := entry.Info()
		if err != nil {
			continue
		}
		// Only list regular files or symlinks resolving to regular files
		if entry.IsDir() {
			continue
		}
		if info.Mode()&os.ModeSymlink != 0 {
			resolved, err := filepath.EvalSymlinks(filepath.Join(targetDir, entry.Name()))
			if err != nil {
				continue
			}
			rInfo, err := os.Stat(resolved)
			if err != nil || rInfo.IsDir() {
				continue
			}
			info = rInfo
		}

		results = append(results, &remoteproto.FileInfo{
			Name:      entry.Name(),
			Size:      info.Size(),
			ModTimeNs: info.ModTime().UnixNano(),
			IsDir:     false,
		})
	}

	return results, nil
}

type SnapshotResult struct {
	Lines      []string
	Truncated  bool
	TotalLines int64
}

func (r *FileReader) ReadSnapshot(filename string, lineLimit int32, tail bool) (*SnapshotResult, error) {
	path, err := r.SanitizePath(filename)
	if err != nil {
		return nil, err
	}

	fileInfo, err := os.Stat(path)
	if err != nil {
		if os.IsNotExist(err) {
			return nil, ErrFileNotFound
		}
		return nil, err
	}
	if fileInfo.IsDir() {
		return nil, ErrPermissionDenied
	}

	if lineLimit <= 0 {
		lineLimit = DefaultLineLimit
	} else if lineLimit > MaxLineLimit {
		lineLimit = MaxLineLimit
	}

	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()

	lowerName := strings.ToLower(filename)
	isTarGz := strings.HasSuffix(lowerName, ".tar.gz") || strings.HasSuffix(lowerName, ".tgz")
	isGz := strings.HasSuffix(lowerName, ".gz")

	var lines []string
	var totalLines int64

	if isTarGz {
		gzReader, err := gzip.NewReader(file)
		if err != nil {
			return nil, fmt.Errorf("%w: %v", ErrInvalidArchive, err)
		}
		defer gzReader.Close()

		tarReader := tar.NewReader(io.LimitReader(gzReader, MaxDecompressedBytes))
		var memberFound bool
		for {
			header, err := tarReader.Next()
			if err == io.EOF {
				break
			}
			if err != nil {
				return nil, fmt.Errorf("%w: %v", ErrInvalidArchive, err)
			}
			cleanName := filepath.Clean(header.Name)
			if filepath.IsAbs(cleanName) || strings.HasPrefix(cleanName, "..") || strings.Contains(header.Name, ":") {
				return nil, fmt.Errorf("%w: unsafe member path", ErrInvalidArchive)
			}
			if header.Typeflag == tar.TypeDir {
				continue
			}
			if header.Typeflag != tar.TypeReg && header.Typeflag != tar.TypeRegA {
				return nil, fmt.Errorf("%w: tar archives cannot contain links or special files", ErrInvalidArchive)
			}
			if memberFound {
				return nil, fmt.Errorf("%w: tar archive contains multiple files", ErrInvalidArchive)
			}
			memberFound = true
			scanner := bufio.NewScanner(tarReader)
			buf := make([]byte, 64*1024)
			scanner.Buffer(buf, 10*1024*1024)
			var ringBuf []string
			if tail && lineLimit > 0 {
				ringBuf = make([]string, 0, lineLimit)
			}
			for scanner.Scan() {
				totalLines++
				text := strings.TrimRight(scanner.Text(), "\r\n")
				if tail {
					if len(ringBuf) < int(lineLimit) {
						ringBuf = append(ringBuf, text)
					} else {
						ringBuf[int(totalLines-1)%int(lineLimit)] = text
					}
				} else {
					if totalLines <= int64(lineLimit) {
						lines = append(lines, text)
					}
				}
			}
			if tail {
				if totalLines <= int64(lineLimit) {
					lines = ringBuf
				} else {
					start := int(totalLines % int64(lineLimit))
					lines = make([]string, lineLimit)
					copy(lines, ringBuf[start:])
					copy(lines[int(lineLimit)-start:], ringBuf[:start])
				}
			}
			if err := scanner.Err(); err != nil && !errors.Is(err, io.EOF) {
				return nil, fmt.Errorf("%w: %v", ErrInvalidArchive, err)
			}
		}
		if !memberFound {
			return nil, fmt.Errorf("%w: tar archive contains no regular log file", ErrInvalidArchive)
		}
		return &SnapshotResult{
			Lines:      lines,
			Truncated:  totalLines > int64(lineLimit),
			TotalLines: totalLines,
		}, nil
	}

	var reader io.Reader = file
	if isGz {
		gzReader, err := gzip.NewReader(file)
		if err != nil {
			return nil, fmt.Errorf("%w: %v", ErrInvalidArchive, err)
		}
		defer gzReader.Close()
		reader = io.LimitReader(gzReader, MaxDecompressedBytes)
	}

	scanner := bufio.NewScanner(reader)
	// Allow larger log line buffer
	buf := make([]byte, 64*1024)
	scanner.Buffer(buf, 10*1024*1024)

	var ringBuf []string
	if tail && lineLimit > 0 {
		ringBuf = make([]string, 0, lineLimit)
	}

	for scanner.Scan() {
		totalLines++
		text := strings.TrimRight(scanner.Text(), "\r\n")
		if tail {
			if len(ringBuf) < int(lineLimit) {
				ringBuf = append(ringBuf, text)
			} else {
				ringBuf[int(totalLines-1)%int(lineLimit)] = text
			}
		} else {
			if totalLines <= int64(lineLimit) {
				lines = append(lines, text)
			}
		}
	}

	if tail {
		if totalLines <= int64(lineLimit) {
			lines = ringBuf
		} else {
			start := int(totalLines % int64(lineLimit))
			lines = make([]string, lineLimit)
			copy(lines, ringBuf[start:])
			copy(lines[int(lineLimit)-start:], ringBuf[:start])
		}
	}

	if err := scanner.Err(); err != nil && !errors.Is(err, io.EOF) {
		if isGz {
			return nil, fmt.Errorf("%w: %v", ErrInvalidArchive, err)
		}
		return nil, err
	}

	return &SnapshotResult{
		Lines:      lines,
		Truncated:  totalLines > int64(lineLimit),
		TotalLines: totalLines,
	}, nil
}

type fileState struct {
	size         int64
	modTime      time.Time
	anchor       []byte
	offset       int64
	lines        int64
	partial      string
	pendingReset bool
}

func (r *FileReader) FollowLog(
	ctx context.Context,
	filename string,
	fromLine int64,
	lineLimit int32,
	out chan<- *remoteproto.LogChunkResponse,
) error {
	path, err := r.SanitizePath(filename)
	if err != nil {
		return err
	}

	if lineLimit <= 0 {
		lineLimit = DefaultLineLimit
	} else if lineLimit > MaxLineLimit {
		lineLimit = MaxLineLimit
	}

	state := &fileState{}
	interval := 200 * time.Millisecond

	// Initial check and stream
	state.reset()
	if err := r.checkAndStream(ctx, path, state, fromLine, int(lineLimit), out); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}

	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
			if err := r.checkAndStream(ctx, path, state, 0, int(lineLimit), out); err != nil {
				if errors.Is(err, os.ErrNotExist) {
					// File temporarily removed during rotation; reset state and set pendingReset
					state.reset()
					state.pendingReset = true
					continue
				}
				return err
			}
		}
	}
}

func (s *fileState) reset() {
	s.size = 0
	s.modTime = time.Time{}
	s.anchor = nil
	s.offset = 0
	s.lines = 0
	s.partial = ""
}

func (r *FileReader) checkAndStream(
	ctx context.Context,
	path string,
	state *fileState,
	fromLine int64,
	lineLimit int,
	out chan<- *remoteproto.LogChunkResponse,
) error {
	info, err := os.Stat(path)
	if err != nil {
		return err
	}

	reset := state.pendingReset
	state.pendingReset = false

	if state.offset > info.Size() {
		// File truncated
		reset = true
	} else if state.offset > 0 {
		// Check anchor bytes
		file, err := os.Open(path)
		if err != nil {
			return err
		}
		anchorLen := int64(len(state.anchor))
		if anchorLen > 0 && state.offset >= anchorLen {
			buf := make([]byte, anchorLen)
			_, err := file.ReadAt(buf, state.offset-anchorLen)
			if err != nil || string(buf) != string(state.anchor) {
				reset = true
			}
		}
		file.Close()
	}

	if reset {
		state.reset()
	}

	if state.offset == info.Size() && !info.ModTime().After(state.modTime) && state.offset > 0 && !reset {
		return nil
	}

	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()

	if _, err := file.Seek(state.offset, io.SeekStart); err != nil {
		return err
	}

	var newLines []string
	reader := bufio.NewReader(file)
	var readBytes int64

	for {
		chunk, err := reader.ReadString('\n')
		if len(chunk) > 0 {
			if strings.HasSuffix(chunk, "\n") {
				readBytes += int64(len(chunk))
				lineText := strings.TrimRight(chunk, "\r\n")
				state.lines++
				newLines = append(newLines, lineText)
			}
		}
		if err != nil {
			if errors.Is(err, io.EOF) {
				break
			}
			return err
		}
	}

	state.offset += readBytes
	state.modTime = info.ModTime()

	// Update anchor from end of file
	anchorSize := int64(128)
	if state.offset < anchorSize {
		anchorSize = state.offset
	}
	if anchorSize > 0 {
		anchorBuf := make([]byte, anchorSize)
		_, _ = file.ReadAt(anchorBuf, state.offset-anchorSize)
		state.anchor = anchorBuf
	}

	if len(newLines) == 0 && !reset {
		return nil
	}

	total := state.lines
	replaceFrom := total - int64(len(newLines)) + 1
	if replaceFrom < 1 {
		replaceFrom = 1
	}

	if fromLine > 0 && replaceFrom <= fromLine {
		skip := fromLine - replaceFrom + 1
		if skip >= int64(len(newLines)) {
			newLines = nil
		} else {
			newLines = newLines[skip:]
			replaceFrom = fromLine + 1
		}
	} else if (reset || replaceFrom == 1) && lineLimit > 0 && len(newLines) > lineLimit {
		excess := len(newLines) - lineLimit
		newLines = newLines[excess:]
		replaceFrom += int64(excess)
	}

	if len(newLines) == 0 && !reset {
		return nil
	}

	const maxLinesPerMsg = 500
	if len(newLines) == 0 && reset {
		resp := &remoteproto.LogChunkResponse{
			Lines:       []string{},
			TotalLines:  total,
			Reset_:      reset,
			ReplaceFrom: replaceFrom,
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case out <- resp:
		}
		return nil
	}

	for i := 0; i < len(newLines); i += maxLinesPerMsg {
		end := i + maxLinesPerMsg
		if end > len(newLines) {
			end = len(newLines)
		}
		resp := &remoteproto.LogChunkResponse{
			Lines:       newLines[i:end],
			TotalLines:  total,
			Reset_:      reset && (i == 0),
			ReplaceFrom: replaceFrom + int64(i),
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case out <- resp:
		}
	}

	return nil
}
