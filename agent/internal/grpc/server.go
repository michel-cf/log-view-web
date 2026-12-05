package grpcserver

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/subtle"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"errors"
	"fmt"
	"math/big"
	"net"
	"os"
	"runtime"
	"strings"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"

	"log-view-agent/internal/reader"
	remoteproto "log-view-agent/proto"
)

type ServerConfig struct {
	ListenAddr  string
	AuthKey     string
	AuthKeyFile string
	AllowNoAuth bool
	BaseDir     string
	TLSCert     string
	TLSKey      string
	Insecure    bool
	Version     string
}

type RemoteServer struct {
	remoteproto.UnimplementedRemoteLogServiceServer
	fileReader *reader.FileReader
	authKey    string
	version    string
	startTime  time.Time
}

func NewRemoteServer(fileReader *reader.FileReader, authKey string, version string) *RemoteServer {
	if version == "" {
		version = "0.1.0"
	}
	return &RemoteServer{
		fileReader: fileReader,
		authKey:    authKey,
		version:    version,
		startTime:  time.Now(),
	}
}

func (s *RemoteServer) ListFiles(ctx context.Context, req *remoteproto.ListFilesRequest) (*remoteproto.ListFilesResponse, error) {
	files, err := s.fileReader.ListFiles(req.GetPath())
	if err != nil {
		return nil, mapError(err)
	}
	return &remoteproto.ListFilesResponse{Files: files}, nil
}

func (s *RemoteServer) ReadSnapshot(req *remoteproto.ReadSnapshotRequest, stream grpc.ServerStreamingServer[remoteproto.ReadSnapshotResponse]) error {
	snap, err := s.fileReader.ReadSnapshot(req.GetFilename(), req.GetLineLimit(), req.GetTail())
	if err != nil {
		return mapError(err)
	}

	// Stream response in chunks of lines (e.g. 1000 lines per chunk) for responsiveness
	chunkSize := 1000
	total := len(snap.Lines)
	if total == 0 {
		return stream.Send(&remoteproto.ReadSnapshotResponse{
			Lines:      []string{},
			Truncated:  snap.Truncated,
			TotalLines: snap.TotalLines,
		})
	}

	for i := 0; i < total; i += chunkSize {
		end := i + chunkSize
		if end > total {
			end = total
		}
		resp := &remoteproto.ReadSnapshotResponse{
			Lines:      snap.Lines[i:end],
			Truncated:  snap.Truncated,
			TotalLines: snap.TotalLines,
		}
		if err := stream.Send(resp); err != nil {
			return err
		}
	}

	return nil
}

func (s *RemoteServer) FollowLog(req *remoteproto.FollowLogRequest, stream grpc.ServerStreamingServer[remoteproto.LogChunkResponse]) error {
	ch := make(chan *remoteproto.LogChunkResponse, 100)
	ctx := stream.Context()

	errCh := make(chan error, 1)
	go func() {
		errCh <- s.fileReader.FollowLog(ctx, req.GetFilename(), req.GetFromLine(), req.GetLineLimit(), ch)
	}()

	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case err := <-errCh:
			if err != nil && !errors.Is(err, context.Canceled) {
				return mapError(err)
			}
			return nil
		case chunk, ok := <-ch:
			if !ok {
				return nil
			}
			if err := stream.Send(chunk); err != nil {
				return err
			}
		}
	}
}

func (s *RemoteServer) GetStatus(ctx context.Context, req *remoteproto.StatusRequest) (*remoteproto.StatusResponse, error) {
	return &remoteproto.StatusResponse{
		Version:       s.version,
		Os:            runtime.GOOS,
		Arch:          runtime.GOARCH,
		BaseDir:       s.fileReader.BaseDir(),
		UptimeSeconds: int64(time.Since(s.startTime).Seconds()),
	}, nil
}

func mapError(err error) error {
	if errors.Is(err, reader.ErrPermissionDenied) {
		return status.Error(codes.PermissionDenied, err.Error())
	}
	if errors.Is(err, reader.ErrFileNotFound) || errors.Is(err, os.ErrNotExist) {
		return status.Error(codes.NotFound, err.Error())
	}
	if errors.Is(err, reader.ErrInvalidArchive) {
		return status.Error(codes.InvalidArgument, err.Error())
	}
	return status.Error(codes.Internal, err.Error())
}

// Auth interceptors
func (s *RemoteServer) UnaryAuthInterceptor(
	ctx context.Context,
	req any,
	info *grpc.UnaryServerInfo,
	handler grpc.UnaryHandler,
) (any, error) {
	if err := s.authenticate(ctx); err != nil {
		return nil, err
	}
	return handler(ctx, req)
}

func (s *RemoteServer) StreamAuthInterceptor(
	srv any,
	ss grpc.ServerStream,
	info *grpc.StreamServerInfo,
	handler grpc.StreamHandler,
) error {
	if err := s.authenticate(ss.Context()); err != nil {
		return err
	}
	return handler(srv, ss)
}

func (s *RemoteServer) authenticate(ctx context.Context) error {
	if s.authKey == "" {
		return nil
	}

	md, ok := metadata.FromIncomingContext(ctx)
	if !ok {
		return status.Error(codes.Unauthenticated, "authentication required: missing metadata")
	}

	var token string
	if vals := md.Get("x-auth-key"); len(vals) > 0 {
		token = vals[0]
	} else if vals := md.Get("auth-key"); len(vals) > 0 {
		token = vals[0]
	} else if vals := md.Get("authorization"); len(vals) > 0 {
		authHeader := vals[0]
		if strings.HasPrefix(strings.ToLower(authHeader), "bearer ") {
			token = strings.TrimSpace(authHeader[7:])
		} else {
			token = authHeader
		}
	}

	if token == "" || subtle.ConstantTimeCompare([]byte(token), []byte(s.authKey)) != 1 {
		return status.Error(codes.Unauthenticated, "unauthenticated: invalid or missing authentication key")
	}

	return nil
}

func GenerateSelfSignedCert() (tls.Certificate, error) {
	priv, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		return tls.Certificate{}, err
	}

	template := x509.Certificate{
		SerialNumber: big.NewInt(time.Now().UnixNano()),
		Subject: pkix.Name{
			Organization: []string{"Log View Agent Self-Signed"},
			CommonName:   "localhost",
		},
		NotBefore:             time.Now().Add(-1 * time.Hour),
		NotAfter:              time.Now().Add(365 * 24 * time.Hour),
		KeyUsage:              x509.KeyUsageKeyEncipherment | x509.KeyUsageDigitalSignature,
		ExtKeyUsage:           []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
		BasicConstraintsValid: true,
		IPAddresses: []net.IP{
			net.ParseIP("127.0.0.1"),
			net.ParseIP("::1"),
		},
		DNSNames: []string{
			"localhost",
		},
	}

	if hostname, err := os.Hostname(); err == nil && hostname != "" {
		template.DNSNames = append(template.DNSNames, hostname)
	}

	derBytes, err := x509.CreateCertificate(rand.Reader, &template, &template, &priv.PublicKey, priv)
	if err != nil {
		return tls.Certificate{}, err
	}

	certPEM := pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: derBytes})
	keyPEM := pem.EncodeToMemory(&pem.Block{Type: "RSA PRIVATE KEY", Bytes: x509.MarshalPKCS1PrivateKey(priv)})

	return tls.X509KeyPair(certPEM, keyPEM)
}

func CreateGRPCServer(cfg ServerConfig) (*grpc.Server, *RemoteServer, error) {
	if cfg.AuthKey == "" && !cfg.AllowNoAuth {
		return nil, nil, errors.New("refusing to start: --auth-key is required unless --allow-no-auth is specified")
	}

	fileReader, err := reader.NewFileReader(cfg.BaseDir)
	if err != nil {
		return nil, nil, fmt.Errorf("failed to init file reader: %w", err)
	}

	remoteServer := NewRemoteServer(fileReader, cfg.AuthKey, cfg.Version)

	var serverOpts []grpc.ServerOption
	if !cfg.Insecure {
		var cert tls.Certificate
		if cfg.TLSCert != "" && cfg.TLSKey != "" {
			var err error
			cert, err = tls.LoadX509KeyPair(cfg.TLSCert, cfg.TLSKey)
			if err != nil {
				return nil, nil, fmt.Errorf("failed to load TLS key pair: %w", err)
			}
		} else {
			var err error
			cert, err = GenerateSelfSignedCert()
			if err != nil {
				return nil, nil, fmt.Errorf("failed to generate self-signed TLS cert: %w", err)
			}
		}
		tlsConfig := &tls.Config{
			Certificates: []tls.Certificate{cert},
		}
		serverOpts = append(serverOpts, grpc.Creds(credentials.NewTLS(tlsConfig)))
	}

	serverOpts = append(serverOpts,
		grpc.UnaryInterceptor(remoteServer.UnaryAuthInterceptor),
		grpc.StreamInterceptor(remoteServer.StreamAuthInterceptor),
	)

	grpcServer := grpc.NewServer(serverOpts...)
	remoteproto.RegisterRemoteLogServiceServer(grpcServer, remoteServer)

	return grpcServer, remoteServer, nil
}
