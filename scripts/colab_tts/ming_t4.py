# Colab T4：Ming-3.0-tts 0.5B 測試（台灣讀者用測試句）
import subprocess, os, sys
def sh(cmd):
    print('>>>', cmd, flush=True)
    r = subprocess.run(cmd, shell=True, executable='/bin/bash')
    if r.returncode != 0:
        print('FAILED rc=', r.returncode, flush=True); sys.exit(r.returncode)
sh('cd /content && rm -rf Ming-3.0-tts && git clone --depth 1 https://github.com/inclusionAI/Ming-3.0-tts.git')
sh('cd /content/Ming-3.0-tts && pip install -q -r requirements.txt')
import torch
print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), flush=True)
sh('cd /content/Ming-3.0-tts && mkdir -p output && python infer.py --model_path inclusionAI/Ming-3.0-tts-0.5b --task TTS --text "這個 feature 明天上線，我們今天先試用看看。" --prompt_wav_path data/voice_presets/voice_audio/lingguang.wav --prompt_text "诶，你今天有空吗？我们能不能聊聊这件事啊？" --use_spk_emb --output output/tts.wav')
sh('ls -lh /content/Ming-3.0-tts/output/tts.wav')
print('MING_OK', flush=True)
