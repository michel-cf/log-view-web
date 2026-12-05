package service

import (
	"fmt"
	"log"
	"net"
	"os"
	"path/filepath"

	"github.com/kardianos/service"
	"google.golang.org/grpc"

	grpcserver "log-view-agent/internal/grpc"
)

type Program struct {
	cfg        grpcserver.ServerConfig
	grpcServer *grpc.Server
	listener   net.Listener
	exit       chan struct{}
}

func NewProgram(cfg grpcserver.ServerConfig) *Program {
	return &Program{
		cfg:  cfg,
		exit: make(chan struct{}),
	}
}

func (p *Program) Start(s service.Service) error {
	go p.run()
	return nil
}

func (p *Program) run() {
	lis, err := net.Listen("tcp", p.cfg.ListenAddr)
	if err != nil {
		log.Fatalf("failed to listen on %s: %v", p.cfg.ListenAddr, err)
	}
	p.listener = lis

	server, _, err := grpcserver.CreateGRPCServer(p.cfg)
	if err != nil {
		log.Fatalf("failed to create gRPC server: %v", err)
	}
	p.grpcServer = server

	log.Printf("Log View Agent %s listening on %s (base_dir=%s, insecure=%v)",
		p.cfg.Version, p.cfg.ListenAddr, p.cfg.BaseDir, p.cfg.Insecure)

	if err := p.grpcServer.Serve(lis); err != nil && err != grpc.ErrServerStopped {
		log.Printf("gRPC server error: %v", err)
	}
	close(p.exit)
}

func (p *Program) Stop(s service.Service) error {
	log.Println("Stopping Log View Agent...")
	if p.grpcServer != nil {
		p.grpcServer.GracefulStop()
	}
	if p.listener != nil {
		p.listener.Close()
	}
	return nil
}

func RunService(cfg grpcserver.ServerConfig, action string) error {
	prg := NewProgram(cfg)

	absBaseDir, err := filepath.Abs(cfg.BaseDir)
	if err != nil {
		absBaseDir = cfg.BaseDir
	}

	svcConfig := &service.Config{
		Name:        "log-view-agent",
		DisplayName: "Log View Web Remote Agent",
		Description: "Secure lightweight gRPC agent for remote log reading and live tailing.",
		Arguments: []string{
			"--listen", cfg.ListenAddr,
			"--base-dir", absBaseDir,
		},
	}

	// Protect auth key from plaintext exposure in service unit / process list
	if cfg.AuthKeyFile != "" {
		absKeyFile, err := filepath.Abs(cfg.AuthKeyFile)
		if err == nil {
			svcConfig.Arguments = append(svcConfig.Arguments, "--auth-key-file", absKeyFile)
		} else {
			svcConfig.Arguments = append(svcConfig.Arguments, "--auth-key-file", cfg.AuthKeyFile)
		}
	} else if cfg.AuthKey != "" {
		keyFilePath := filepath.Join(absBaseDir, ".log-view-agent.key")
		if action == "install" {
			_ = os.MkdirAll(absBaseDir, 0755)
			if err := os.WriteFile(keyFilePath, []byte(cfg.AuthKey), 0600); err != nil {
				return fmt.Errorf("failed to save auth key to secure key file: %w", err)
			}
		}
		svcConfig.Arguments = append(svcConfig.Arguments, "--auth-key-file", keyFilePath)
	}

	if cfg.AllowNoAuth {
		svcConfig.Arguments = append(svcConfig.Arguments, "--allow-no-auth")
	}

	if cfg.TLSCert != "" {
		absCert, err := filepath.Abs(cfg.TLSCert)
		if err == nil {
			svcConfig.Arguments = append(svcConfig.Arguments, "--tls-cert", absCert)
		} else {
			svcConfig.Arguments = append(svcConfig.Arguments, "--tls-cert", cfg.TLSCert)
		}
	}
	if cfg.TLSKey != "" {
		absKey, err := filepath.Abs(cfg.TLSKey)
		if err == nil {
			svcConfig.Arguments = append(svcConfig.Arguments, "--tls-key", absKey)
		} else {
			svcConfig.Arguments = append(svcConfig.Arguments, "--tls-key", cfg.TLSKey)
		}
	}
	if cfg.Insecure {
		svcConfig.Arguments = append(svcConfig.Arguments, "--insecure")
	}

	s, err := service.New(prg, svcConfig)
	if err != nil {
		return fmt.Errorf("service initialization error: %w", err)
	}

	if action != "" && action != "run" {
		switch action {
		case "install":
			err := s.Install()
			if err != nil {
				return fmt.Errorf("failed to install service: %w", err)
			}
			fmt.Println("Service log-view-agent successfully installed.")
			return nil
		case "uninstall":
			err := s.Uninstall()
			if err != nil {
				return fmt.Errorf("failed to uninstall service: %w", err)
			}
			fmt.Println("Service log-view-agent successfully uninstalled.")
			return nil
		case "start":
			err := s.Start()
			if err != nil {
				return fmt.Errorf("failed to start service: %w", err)
			}
			fmt.Println("Service log-view-agent started.")
			return nil
		case "stop":
			err := s.Stop()
			if err != nil {
				return fmt.Errorf("failed to stop service: %w", err)
			}
			fmt.Println("Service log-view-agent stopped.")
			return nil
		case "restart":
			err := s.Restart()
			if err != nil {
				return fmt.Errorf("failed to restart service: %w", err)
			}
			fmt.Println("Service log-view-agent restarted.")
			return nil
		case "status":
			status, err := s.Status()
			if err != nil {
				return fmt.Errorf("failed to get service status: %w", err)
			}
			switch status {
			case service.StatusRunning:
				fmt.Println("Status: Running")
			case service.StatusStopped:
				fmt.Println("Status: Stopped")
			default:
				fmt.Println("Status: Unknown")
			}
			return nil
		default:
			return fmt.Errorf("unknown service action: %s (valid: install, uninstall, start, stop, restart, status)", action)
		}
	}

	// Interactive / direct foreground run
	if service.Interactive() {
		prg.run()
		return nil
	}

	return s.Run()
}
