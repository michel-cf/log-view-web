.PHONY: all build build-all build-linux build-windows test proto-gen clean

GO ?= $(shell which go 2>/dev/null || echo $(HOME)/go/bin/go)
BINARY_NAME=log-view-agent
BIN_DIR=../bin

all: test build

build:
	@mkdir -p $(BIN_DIR)
	$(GO) build -ldflags="-s -w" -o $(BIN_DIR)/$(BINARY_NAME) ./cmd/log-view-agent

build-all: build-linux build-windows

build-linux:
	@mkdir -p $(BIN_DIR)
	CGO_ENABLED=0 GOOS=linux GOARCH=amd64 $(GO) build -ldflags="-s -w" -o $(BIN_DIR)/$(BINARY_NAME)-linux-amd64 ./cmd/log-view-agent

build-windows:
	@mkdir -p $(BIN_DIR)
	CGO_ENABLED=0 GOOS=windows GOARCH=amd64 $(GO) build -ldflags="-s -w" -o $(BIN_DIR)/$(BINARY_NAME)-windows-amd64.exe ./cmd/log-view-agent

test:
	$(GO) test -v ./...

proto-gen:
	protoc -I=../src/proto --go_out=proto --go_opt=paths=source_relative --go-grpc_out=proto --go-grpc_opt=paths=source_relative ../src/proto/remote.proto

clean:
	rm -rf $(BIN_DIR)/$(BINARY_NAME)*
