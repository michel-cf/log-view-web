import { resolve } from "node:path";
import process from "node:process";

const defaultPython = process.platform === "win32"
  ? resolve("..", "..", ".venv", "Scripts", "python.exe")
  : resolve("..", "..", ".venv", "bin", "python");

export const pythonBin = process.env.PYTHON_BIN || defaultPython;
