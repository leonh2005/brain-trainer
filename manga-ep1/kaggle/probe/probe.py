"""Kaggle GPU 卡位 probe：只輸出環境資訊，不訓練不下載。"""
import subprocess, time, os

def run(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e:
        return f"ERR: {e}"

print("=== START ===", time.strftime("%Y-%m-%d %H:%M:%S"), flush=True)
print("=== GPU (nvidia-smi) ===")
print(run("nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv") or "nvidia-smi not found")
print()
print(run("nvidia-smi | head -12"))
print("=== CUDA ===")
print(run("nvcc --version 2>&1 | tail -3"))
try:
    import torch
    print("torch:", torch.__version__, "| cuda available:", torch.cuda.is_available())
    if torch.cuda.is_available():
        print("device:", torch.cuda.get_device_name(0))
        print("vram GB:", round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1))
except Exception as e:
    print("torch import failed:", e)
print("=== DISK ===")
print(run("df -h /kaggle/working /kaggle/temp / 2>/dev/null | head -5"))
print("=== CPU / RAM ===")
print(run("nproc") + " cores")
print(run("free -h | head -2"))
print("=== INTERNET ===")
print(run("timeout 10 curl -sI https://huggingface.co -o /dev/null -w '%{http_code}' 2>&1") or "no curl")
print("=== DONE ===", time.strftime("%Y-%m-%d %H:%M:%S"))
