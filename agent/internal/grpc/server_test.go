package grpcserver

import (
	"context"
	"net"
	"os"
	"path/filepath"
	"testing"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"

	remoteproto "log-view-agent/proto"
)

func TestGRPCServerAuthAndRPC(t *testing.T) {
	tempDir, err := os.MkdirTemp("", "log-view-grpc-test-*")
	if err != nil {
		t.Fatalf("failed to create temp dir: %v", err)
	}
	defer os.RemoveAll(tempDir)

	testFile := filepath.Join(tempDir, "server_test.log")
	if err := os.WriteFile(testFile, []byte("line A\nline B\nline C\n"), 0644); err != nil {
		t.Fatalf("failed to write test file: %v", err)
	}

	authKey := "secret-token-123"
	cfg := ServerConfig{
		ListenAddr: "127.0.0.1:0",
		AuthKey:    authKey,
		BaseDir:    tempDir,
		Insecure:   true,
		Version:    "0.1.0",
	}

	lis, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("failed to listen: %v", err)
	}
	defer lis.Close()

	server, _, err := CreateGRPCServer(cfg)
	if err != nil {
		t.Fatalf("CreateGRPCServer failed: %v", err)
	}

	go func() {
		_ = server.Serve(lis)
	}()
	defer server.Stop()

	// Connect client
	conn, err := grpc.NewClient(lis.Addr().String(), grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		t.Fatalf("grpc.NewClient failed: %v", err)
	}
	defer conn.Close()

	client := remoteproto.NewRemoteLogServiceClient(conn)

	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	// 1. Unauthenticated request should fail with UNAUTHENTICATED
	_, err = client.ListFiles(ctx, &remoteproto.ListFilesRequest{})
	if err == nil {
		t.Fatalf("expected error for unauthenticated request, got nil")
	}
	if st, ok := status.FromError(err); !ok || st.Code() != codes.Unauthenticated {
		t.Fatalf("expected UNAUTHENTICATED error, got %v", err)
	}

	// 2. Authenticated request with wrong key should fail
	badCtx := metadata.AppendToOutgoingContext(ctx, "x-auth-key", "wrong-key")
	_, err = client.ListFiles(badCtx, &remoteproto.ListFilesRequest{})
	if st, ok := status.FromError(err); !ok || st.Code() != codes.Unauthenticated {
		t.Fatalf("expected UNAUTHENTICATED for wrong key, got %v", err)
	}

	// 3. Authenticated request with correct key
	authCtx := metadata.AppendToOutgoingContext(ctx, "x-auth-key", authKey)
	listResp, err := client.ListFiles(authCtx, &remoteproto.ListFilesRequest{})
	if err != nil {
		t.Fatalf("ListFiles failed with auth key: %v", err)
	}
	if len(listResp.Files) != 1 || listResp.Files[0].Name != "server_test.log" {
		t.Fatalf("unexpected ListFiles response: %+v", listResp)
	}

	// 4. GetStatus
	statusResp, err := client.GetStatus(authCtx, &remoteproto.StatusRequest{})
	if err != nil {
		t.Fatalf("GetStatus failed: %v", err)
	}
	if statusResp.Version != "0.1.0" || statusResp.BaseDir == "" {
		t.Fatalf("unexpected GetStatus response: %+v", statusResp)
	}

	// 5. ReadSnapshot
	snapStream, err := client.ReadSnapshot(authCtx, &remoteproto.ReadSnapshotRequest{
		Filename:  "server_test.log",
		LineLimit: 10,
	})
	if err != nil {
		t.Fatalf("ReadSnapshot failed: %v", err)
	}

	chunk, err := snapStream.Recv()
	if err != nil {
		t.Fatalf("snapStream.Recv failed: %v", err)
	}
	if len(chunk.Lines) != 3 || chunk.TotalLines != 3 {
		t.Fatalf("unexpected snapshot chunk: %+v", chunk)
	}

	// 6. Path Traversal should return PermissionDenied on stream Recv
	snapStreamBad, errBad := client.ReadSnapshot(authCtx, &remoteproto.ReadSnapshotRequest{
		Filename:  "../passwd",
		LineLimit: 10,
	})
	if errBad != nil {
		if st, ok := status.FromError(errBad); !ok || st.Code() != codes.PermissionDenied {
			t.Fatalf("expected PermissionDenied for path traversal, got %v", errBad)
		}
	} else {
		_, errRecv := snapStreamBad.Recv()
		if st, ok := status.FromError(errRecv); !ok || st.Code() != codes.PermissionDenied {
			t.Fatalf("expected PermissionDenied for path traversal on Recv, got %v", errRecv)
		}
	}
}
