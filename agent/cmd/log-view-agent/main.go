package main

import (
	"flag"
	"fmt"
	"log"
	"os"
	"strings"

	grpcserver "log-view-agent/internal/grpc"
	"log-view-agent/internal/service"
)

const AppVersion = "0.1.0"

func main() {
	listenAddr := flag.String("listen", "0.0.0.0:50051", "TCP address to listen on")
	authKey := flag.String("auth-key", "", "Authentication token / API key required for incoming gRPC connections")
	authKeyFile := flag.String("auth-key-file", "", "Path to file containing authentication token / API key")
	allowNoAuth := flag.Bool("allow-no-auth", false, "Explicitly allow unauthenticated access when --auth-key is not provided")
	baseDir := flag.String("base-dir", ".", "Base directory allowed for log file access")
	tlsCert := flag.String("tls-cert", "", "Path to TLS certificate file (PEM format). If omitted, a self-signed certificate is auto-generated.")
	tlsKey := flag.String("tls-key", "", "Path to TLS private key file (PEM format)")
	insecure := flag.Bool("insecure", false, "Enable unencrypted plaintext gRPC (testing only)")
	serviceAction := flag.String("service", "", "Service management command: install, uninstall, start, stop, restart, status")
	showVersion := flag.Bool("version", false, "Show agent version and exit")

	flag.Parse()

	if *showVersion {
		fmt.Printf("log-view-agent version %s\n", AppVersion)
		return
	}

	key := *authKey
	if key == "" && *authKeyFile != "" {
		data, err := os.ReadFile(*authKeyFile)
		if err != nil {
			log.Fatalf("Fatal: failed to read auth key file %s: %v", *authKeyFile, err)
		}
		key = strings.TrimSpace(string(data))
	}
	if key == "" && os.Getenv("LOG_VIEW_AUTH_KEY") != "" {
		key = strings.TrimSpace(os.Getenv("LOG_VIEW_AUTH_KEY"))
	}

	action := *serviceAction
	// Support positional service commands: log-view-agent service install
	args := flag.Args()
	if len(args) > 0 {
		if args[0] == "service" && len(args) > 1 {
			action = args[1]
		} else if len(args) == 1 && (args[0] == "install" || args[0] == "uninstall" || args[0] == "start" || args[0] == "stop" || args[0] == "restart" || args[0] == "status") {
			action = args[0]
		}
	}

	cfg := grpcserver.ServerConfig{
		ListenAddr:  *listenAddr,
		AuthKey:     key,
		AuthKeyFile: *authKeyFile,
		AllowNoAuth: *allowNoAuth,
		BaseDir:     *baseDir,
		TLSCert:     *tlsCert,
		TLSKey:      *tlsKey,
		Insecure:    *insecure,
		Version:     AppVersion,
	}

	if err := service.RunService(cfg, action); err != nil {
		log.Fatalf("Fatal: %v", err)
	}
}
