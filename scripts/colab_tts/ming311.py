import subprocess, sys
def sh(cmd, timeout=1800):
    print('>>>', cmd, flush=True)
    r = subprocess.run(cmd, shell=True, executable='/bin/bash', timeout=timeout)
    return r.returncode
sh('cd /content && rm -rf Ming-3.0-tts && git clone --depth 1 https://github.com/inclusionAI/Ming-3.0-tts.git')
sh('cd /content && (test -x bin/micromamba || (curl -Ls https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xvj bin/micromamba))')
sh('/content/bin/micromamba create -y -p /content/py311 python=3.11 pip')
sh('/content/py311/bin/pip install -q -r /content/Ming-3.0-tts/requirements.txt pynini')
rc=sh('cd /content/Ming-3.0-tts && mkdir -p output && /content/py311/bin/python infer.py --model_path inclusionAI/Ming-3.0-tts-0.5b --task TTS --text "這個 feature 明天上線，我們今天先試用看看。" --prompt_wav_path data/voice_presets/voice_audio/lingguang.wav --prompt_text "诶，你今天有空吗？我们能不能聊聊这件事啊？" --use_spk_emb --output output/tts.wav')
print('INFER_RC', rc, flush=True)
sh('ls -lh /content/Ming-3.0-tts/output/tts.wav || true')
