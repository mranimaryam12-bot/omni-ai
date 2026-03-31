import time, os, json, hashlib, re
from datetime import datetime
from flask import Flask, request, jsonify, session, send_file, send_from_directory, Response
import requests as req

app = Flask(__name__)
app.secret_key = "omni-ai-secret-2024"
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
DB = "accounts.json"
UPLOAD_DIR = "uploads"
EXPORT_DIR = "exports"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)

# ============================================
# METS TA CLE OPENROUTER ICI
API_KEY = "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"
# ============================================

def load_accounts():
    if os.path.exists(DB):
        with open(DB, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_accounts(a):
    with open(DB, "w", encoding="utf-8") as f:
        json.dump(a, f, ensure_ascii=False, indent=2)

def hpw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

def web_search(query):
    try:
        from duckduckgo_search import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=5):
                results.append(r.get("title", "") + ": " + r.get("body", ""))
        return "\n\n".join(results) if results else "Aucun resultat."
    except:
        return "Recherche indisponible."

def call_ai(system_prompt, messages, do_search=False):
    msgs = [{"role": "system", "content": system_prompt}]
    if do_search and messages:
        sr = web_search(messages[-1]["content"])
        msgs.append({"role": "system", "content": "Resultats web:\n\n" + sr + "\n\nUtilise ces infos."})
    for m in messages:
        msgs.append({"role": m["role"], "content": m["content"]})
    body = {"model": "openrouter/free", "messages": msgs, "max_tokens": 1500}
    for attempt in range(3):
        try:
            resp = req.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Content-Type": "application/json", "Authorization": "Bearer " + API_KEY},
                json=body, timeout=60
            )
            data = resp.json()
            if "choices" in data and len(data["choices"]) > 0:
                return data["choices"][0]["message"]["content"], None
            time.sleep(3)
        except:
            time.sleep(3)
    return None, "Modele occupe. Reessaie."

def stream_ai(system_prompt, messages, do_search=False):
    msgs = [{"role": "system", "content": system_prompt}]
    if do_search and messages:
        sr = web_search(messages[-1]["content"])
        msgs.append({"role": "system", "content": "Resultats web:\n\n" + sr + "\n\nUtilise ces infos."})
    for m in messages:
        msgs.append({"role": m["role"], "content": m["content"]})
    body = {"model": "openrouter/free", "messages": msgs, "max_tokens": 1500, "stream": True}
    try:
        resp = req.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + API_KEY},
            json=body, timeout=60, stream=True
        )
        for line in resp.iter_lines():
            if line:
                decoded = line.decode("utf-8")
                if decoded.startswith("data: "):
                    chunk = decoded[6:]
                    if chunk.strip() == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk)
                        delta = obj.get("choices", [{}])[0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content
                    except:
                        pass
    except:
        yield "Erreur de connexion. Reessaie."


@app.route("/")
def index():
    return send_file("index.html")

@app.route("/uploads/<path:fn>")
def serve_upload(fn):
    return send_from_directory(UPLOAD_DIR, fn)

@app.route("/exports/<path:fn>")
def serve_export(fn):
    return send_from_directory(EXPORT_DIR, fn)

@app.route("/api/signup", methods=["POST"])
def api_signup():
    d = request.json
    u = d.get("username", "").strip()
    p = d.get("password", "")
    if not u or not p:
        return jsonify({"error": "Remplis tous les champs."}), 400
    if len(u) < 2:
        return jsonify({"error": "Nom trop court."}), 400
    if len(p) < 4:
        return jsonify({"error": "Mot de passe trop court."}), 400
    accounts = load_accounts()
    if u in accounts:
        return jsonify({"error": "Nom deja pris."}), 400
    accounts[u] = {"password": hpw(p), "history": {}, "conversations": []}
    save_accounts(accounts)
    session["user"] = u
    return jsonify({"ok": True, "username": u})

@app.route("/api/login", methods=["POST"])
def api_login():
    d = request.json
    u = d.get("username", "").strip()
    p = d.get("password", "")
    if not u or not p:
        return jsonify({"error": "Remplis tous les champs."}), 400
    accounts = load_accounts()
    if u not in accounts:
        return jsonify({"error": "Compte introuvable."}), 400
    if accounts[u]["password"] != hpw(p):
        return jsonify({"error": "Mot de passe incorrect."}), 400
    session["user"] = u
    return jsonify({"ok": True, "username": u})

@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.pop("user", None)
    return jsonify({"ok": True})

@app.route("/api/me")
def api_me():
    if "user" in session:
        return jsonify({"username": session["user"]})
    return jsonify({"username": None})

@app.route("/api/chat", methods=["POST"])
def api_chat():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    d = request.json
    text, error = call_ai(d.get("system", ""), d.get("messages", []), d.get("search", False))
    if error:
        return jsonify({"error": error}), 500
    u = session["user"]
    accounts = load_accounts()
    if u in accounts:
        key = d.get("mode_key", "chat")
        accounts[u]["history"][key] = d.get("messages", []) + [{"role": "assistant", "content": text}]
        save_accounts(accounts)
    return jsonify({"reply": text})

@app.route("/api/chat_stream", methods=["POST"])
def api_chat_stream():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    d = request.json
    def generate():
        full_text = ""
        for chunk in stream_ai(d.get("system", ""), d.get("messages", []), d.get("search", False)):
            full_text += chunk
            yield "data: " + json.dumps({"chunk": chunk}) + "\n\n"
        yield "data: " + json.dumps({"done": True, "full": full_text}) + "\n\n"
        u = session.get("user")
        if u:
            accounts = load_accounts()
            if u in accounts:
                key = d.get("mode_key", "chat")
                accounts[u]["history"][key] = d.get("messages", []) + [{"role": "assistant", "content": full_text}]
                save_accounts(accounts)
    return Response(generate(), mimetype="text/event-stream")

@app.route("/api/upload", methods=["POST"])
def api_upload():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    if "file" not in request.files:
        return jsonify({"error": "Pas de fichier."}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Fichier vide."}), 400
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    allowed = {"txt", "pdf", "png", "jpg", "jpeg", "gif", "webp", "csv", "md"}
    if ext not in allowed:
        return jsonify({"error": "Type non supporte."}), 400
    safe_name = str(int(time.time())) + "_" + re.sub(r"[^a-zA-Z0-9._-]", "_", f.filename)
    path = os.path.join(UPLOAD_DIR, safe_name)
    f.save(path)
    content = ""
    if ext in ("txt", "csv", "md"):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                content = fh.read()[:5000]
        except:
            content = "[Fichier texte illisible]"
    elif ext == "pdf":
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages[:10]:
                    t = page.extract_text()
                    if t:
                        content += t + "\n"
            content = content[:5000]
        except:
            content = "[PDF - installe pdfplumber: pip install pdfplumber]"
    elif ext in ("png", "jpg", "jpeg", "gif", "webp"):
        content = "[Image uploadee: " + f.filename + "]"
    return jsonify({"ok": True, "filename": safe_name, "content": content, "type": ext})

@app.route("/api/export", methods=["POST"])
def api_export():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    d = request.json
    msgs = d.get("messages", [])
    fmt = d.get("format", "txt")
    fname = "omniai_export_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    if fmt == "pdf":
        try:
            from fpdf import FPDF
            pdf = FPDF()
            pdf.add_page()
            pdf.set_auto_page_break(auto=True, margin=15)
            pdf.set_font("Helvetica", "B", 16)
            pdf.cell(0, 10, "OmniAI - Conversation", ln=True, align="C")
            pdf.set_font("Helvetica", "", 10)
            pdf.cell(0, 8, datetime.now().strftime("%d/%m/%Y %H:%M"), ln=True, align="C")
            pdf.ln(5)
            for m in msgs:
                role = "Vous" if m["role"] == "user" else "OmniAI"
                pdf.set_font("Helvetica", "B", 11)
                pdf.cell(0, 7, role + ":", ln=True)
                pdf.set_font("Helvetica", "", 10)
                text = m.get("content", "")
                text = text.encode("latin-1", "replace").decode("latin-1")
                pdf.multi_cell(0, 5, text)
                pdf.ln(3)
            path = os.path.join(EXPORT_DIR, fname + ".pdf")
            pdf.output(path)
            return jsonify({"ok": True, "url": "/exports/" + fname + ".pdf"})
        except Exception as e:
            return jsonify({"error": "PDF: " + str(e)}), 500
    else:
        text = "OmniAI - Conversation\n" + datetime.now().strftime("%d/%m/%Y %H:%M") + "\n" + "=" * 40 + "\n\n"
        for m in msgs:
            role = "Vous" if m["role"] == "user" else "OmniAI"
            text += role + ":\n" + m.get("content", "") + "\n\n"
        path = os.path.join(EXPORT_DIR, fname + ".txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return jsonify({"ok": True, "url": "/exports/" + fname + ".txt"})

@app.route("/api/generate_image", methods=["POST"])
def api_gen_image():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    d = request.json
    prompt = d.get("prompt", "")
    if not prompt:
        return jsonify({"error": "Donne une description."}), 400
    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.images(prompt + " AI generated art", max_results=1))
            if results and len(results) > 0:
                url = results[0]["image"]
                return jsonify({"ok": True, "url": url})
        return jsonify({"error": "Aucune image trouvee."}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/save_convo", methods=["POST"])
def api_save_convo():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    d = request.json
    u = session["user"]
    accounts = load_accounts()
    if u in accounts:
        if "conversations" not in accounts[u]:
            accounts[u]["conversations"] = []
        convo = {
            "id": len(accounts[u]["conversations"]),
            "title": d.get("title", "Conversation"),
            "mode": d.get("mode", "chat"),
            "messages": d.get("messages", []),
            "date": datetime.now().strftime("%d/%m/%Y %H:%M")
        }
        accounts[u]["conversations"].insert(0, convo)
        if len(accounts[u]["conversations"]) > 50:
            accounts[u]["conversations"] = accounts[u]["conversations"][:50]
        save_accounts(accounts)
    return jsonify({"ok": True})

@app.route("/api/get_convos")
def api_get_convos():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    u = session["user"]
    accounts = load_accounts()
    return jsonify({"conversations": accounts.get(u, {}).get("conversations", [])})

@app.route("/api/delete_convo", methods=["POST"])
def api_delete_convo():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    d = request.json
    u = session["user"]
    accounts = load_accounts()
    if u in accounts and "conversations" in accounts[u]:
        cid = d.get("id", -1)
        accounts[u]["conversations"] = [c for c in accounts[u]["conversations"] if c.get("id") != cid]
        save_accounts(accounts)
    return jsonify({"ok": True})

@app.route("/api/clear", methods=["POST"])
def api_clear():
    if "user" not in session:
        return jsonify({"error": "Non connecte."}), 401
    accounts = load_accounts()
    u = session["user"]
    if u in accounts:
        accounts[u]["history"] = {}
        save_accounts(accounts)
    return jsonify({"ok": True})


if __name__ == "__main__":
    if "COLLE" in API_KEY:
        print("")
        print("  !! Mets ta cle OpenRouter dans app.py ligne 18 !!")
        print("")
    print("  OmniAI v4 -> http://localhost:5000")
    print("  Streaming + Design ameliore")
    print("")
    app.run(debug=True, port=5000)