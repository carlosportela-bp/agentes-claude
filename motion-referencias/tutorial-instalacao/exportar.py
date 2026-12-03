"""Exportação final.

uso: python exportar.py <video_sem_audio.mp4> <mix.wav> <saida.mp4>
H.264 High@4.0, yuv420p, bt709, +faststart, ~7 Mbps (VBV); AAC 160k 48 kHz estéreo.
Escreve <saida>_tmp.mp4, confere com ffprobe e só então renomeia.
"""
import json, os, subprocess, sys

video, mix, saida = sys.argv[1], sys.argv[2], sys.argv[3]
tmp = saida[:-4] + "_tmp.mp4"
cmd = ["ffmpeg", "-v", "error", "-y", "-i", video, "-i", mix,
       "-map", "0:v:0", "-map", "1:a:0",
       "-vf", "scale=1080:1920:flags=lanczos,format=yuv420p",
       "-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-level:v", "4.0",
       "-b:v", "7M", "-maxrate", "8M", "-bufsize", "12M", "-pix_fmt", "yuv420p",
       "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
       "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709",
       "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
       "-r", "30", "-shortest", "-movflags", "+faststart", tmp]
subprocess.run(cmd, check=True)

p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", tmp],
                              capture_output=True, text=True, check=True).stdout)
v = next(s for s in p["streams"] if s["codec_type"] == "video")
a = next(s for s in p["streams"] if s["codec_type"] == "audio")
erros = []
chk = lambda cond, msg: None if cond else erros.append(msg)
chk(v["codec_name"] == "h264", "codec de vídeo")
chk(v.get("profile") == "High", "perfil High")
chk(v.get("level") == 40, "nível 4.0")
chk(v.get("pix_fmt") == "yuv420p", "yuv420p")
chk(v.get("color_space") == "bt709", "bt709")
chk((v["width"], v["height"]) == (1080, 1920), "1080x1920")
chk(v.get("r_frame_rate") == "30/1", "30 fps")
chk(a["codec_name"] == "aac" and a.get("sample_rate") == "48000" and a.get("channels") == 2, "AAC 48k estéreo")
with open(tmp, "rb") as f:
    cab = f.read(200000)
chk(cab.find(b"moov") != -1 and (cab.find(b"mdat") == -1 or cab.find(b"moov") < cab.find(b"mdat")), "faststart")
resumo = dict(duracao=round(float(p["format"]["duration"]), 2), mbps=round(int(p["format"]["bit_rate"]) / 1e6, 2),
              mb=round(os.path.getsize(tmp) / 1e6, 1), video=f"{v['codec_name']} {v.get('profile')}@{v.get('level')/10:.1f} "
              f"{v['pix_fmt']} {v.get('color_space')} {v['width']}x{v['height']} {v['r_frame_rate']} {int(v.get('bit_rate', 0))//1000} kb/s",
              audio=f"{a['codec_name']} {a.get('sample_rate')} Hz {a.get('channels')} ch {int(a.get('bit_rate', 0))//1000} kb/s")
print(resumo)
if erros:
    raise SystemExit("ffprobe reprovou: " + ", ".join(erros) + f" (arquivo fica em {tmp})")
os.replace(tmp, saida)
print("ok ->", saida)
