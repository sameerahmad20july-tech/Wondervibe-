import os, time, subprocess, requests
from anthropic import Anthropic
from dotenv import load_dotenv
load_dotenv()
client = Anthropic()
MODEL = os.getenv("MODEL", "claude-sonnet-5-5")
COUNCIL = os.getenv("COUNCIL_MODELS", MODEL).split(",")

REGISTRY = {
 1:"Trend & Idea Research Agent",2:"Niche Research Agent",3:"Competitor Analysis Agent",4:"Content Strategy Agent",
 5:"Script Writing Agent",6:"Hook & Retention Agent",7:"Storyboard & Scene Planning Agent",8:"Image & Character Generation Agent",
 9:"AI Video Generation Agent",10:"Voice & Audio Agent",11:"Video Editing Agent",12:"Title & Description Agent",
 13:"Thumbnail Agent",14:"Tags & Hashtags Agent",15:"Analytics & Performance Agent",16:"Video Optimization Agent",
 17:"Copyright Protection Agent",18:"Quality & Policy Check Agent",19:"Publishing & Scheduling Agent",20:"Master Automation Agent"}
ORDER = [1,2,3,4,5,6,7,8,9,10,11,12,13,14,16,17,18,15,19]  # Master Agent (20) yahi order chalata hai

PROMPTS = {
 1:"Niche ke 5 trending viral video ideas do, har ek 1 line.",
 2:"Niche ka audience, competition aur content demand samjhao (short).",
 3:"Is niche ke competitor channels ke topics, titles, thumbnail style ka analysis do aur gap batao.",
 4:"Sabse acchha 1 idea chuno aur 7 din ka upload schedule/content calendar do.",
 6:"Script ke liye pehle 5 second ka hook aur retention tips do.",
 7:"Script ko scenes mein todo: har scene ka visual aur camera direction (numbered).",
 12:"3 title options, 1 description, 10 keywords do.",
 13:"3 thumbnail concepts do: text (max 4 words), visual, colors.",
 14:"15 tags aur 8 hashtags do.",
 15:"Is video ke liye views, watch time, CTR, retention ki tracking checklist aur targets do.",
 16:"Script aur title ki kamzoriyan batao aur 5 sudhar do.",
 17:"Script originality, music/image/video licenses ke risks check karo; risks aur safe options do.",
 18:"YouTube community guidelines, repetitive/mass-produced content policy aur AI-content disclosure ke hisaab se check karo. Verdict: PASS ya FIX + wajah.",
}

def ask(system, prompt, model=MODEL):
    r = client.messages.create(model=model, max_tokens=1500, system=system, messages=[{"role":"user","content":prompt}])
    return r.content[0].text

def council(system, prompt):  # Model Council
    d = [ask(system, prompt, m) for m in COUNCIL]
    return d[0] if len(d) == 1 else ask("Tum editor ho. In jawabon se ek sabse behtar final jawab banao.", "\n\n---\n\n".join(d))

def replicate(model, inp):
    tok = os.getenv("REPLICATE_API_TOKEN")
    if not tok or not model: return None
    h = {"Authorization": f"Bearer {tok}"}
    r = requests.post(f"https://api.replicate.com/v1/models/{model}/predictions", headers=h, json={"input": inp}, timeout=60).json()
    for _ in range(90):
        if r.get("status") in ("succeeded", "failed", "canceled"): break
        time.sleep(4); r = requests.get(r["urls"]["get"], headers=h, timeout=30).json()
    o = r.get("output"); return o[0] if isinstance(o, list) else o

def download(url, path):
    open(path, "wb").write(requests.get(url, timeout=300).content); return path

def run(n, ctx, work):
    b = ctx["brand"]; out = ctx["out"]
    sysmsg = f"Tum Wondervibe ka {REGISTRY[n]} ho. Channel tone={b['tone']}, audience={b['audience']}, language={b['language']}. Jawab chhota aur kaam ka do."
    hist = "\n".join(f"[Agent {k}] {str(v)[:700]}" for k, v in out.items())
    if n == 5:
        return council(sysmsg, f"Niche: {ctx['niche']}\n{hist}\nChune hue idea ka 30-60 sec ka original script likho: hook, scenes, dialogue.")
    if n in PROMPTS:
        return ask(sysmsg, f"Niche: {ctx['niche']}\n{PROMPTS[n]}\n\nAb tak ka kaam:\n{hist}")
    if n == 8:
        p = ask(sysmsg, f"Script se main cartoon character ka English image prompt (1 line) likho:\n{out.get(5,'')}")
        u = replicate(os.getenv("IMAGE_MODEL"), {"prompt": p})
        return f"Character prompt: {p}\nImage: {u or 'SKIPPED (REPLICATE key/IMAGE_MODEL nahi)'}"
    if n == 9:
        lines = ask(sysmsg, f"Sirf 4 line do, har line ek English video-scene prompt:\n{out.get(7,'')}").strip().splitlines()[:4]
        clips = []
        for i, l in enumerate(lines):
            u = replicate(os.getenv("VIDEO_MODEL"), {"prompt": l})
            if u: clips.append(download(u, f"{work}/clip{i}.mp4"))
        ctx["clips"] = clips
        return f"{len(clips)} clips bane" if clips else "SKIPPED (VIDEO_MODEL/key nahi)"
    if n == 10:
        t = ask(sysmsg, f"Is script ka sirf bolne wala narration text do, koi label nahi:\n{out.get(5,'')}")
        voice = {"Hindi": "hi-IN-SwaraNeural"}.get(b["language"], "en-US-AriaNeural")
        subprocess.run(["edge-tts", "--voice", voice, "--text", t, "--write-media", f"{work}/voice.mp3"], check=True)
        ctx["voice"] = f"{work}/voice.mp3"; return "Voiceover taiyar"
    if n == 11:
        if not ctx.get("clips"): return "SKIPPED (clips nahi bane)"
        open(f"{work}/list.txt", "w").write("".join(f"file '{c}'\n" for c in ctx["clips"]))
        cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{work}/list.txt"]
        if ctx.get("voice"): cmd += ["-i", ctx["voice"], "-map", "0:v", "-map", "1:a", "-shortest"]
        subprocess.run(cmd + ["-c:v", "libx264", "-c:a", "aac", f"{work}/final.mp4"], check=True)
        ctx["video"] = f"{work}/final.mp4"; return "Final video taiyar"
    if n == 19:
        return "READY: aapki approval ke baad video YouTube par PRIVATE upload hoga." if ctx.get("video") else "Video file nahi bani, upload ruka rahega."
    return "skipped"
