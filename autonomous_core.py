import json
import os
import random
import traceback
from datetime import datetime, timezone

import requests
from supabase import Client, create_client

try:
    import mpmath as mp
    HAS_MPMATH = True
except ImportError:
    HAS_MPMATH = False

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

class MultiAiRiemannEngine:
    def __init__(self) -> None:
        self.sb_url = os.environ.get("SUPABASE_URL", "").strip()
        self.sb_key = os.environ.get("SUPABASE_KEY", "").strip()
        self.groq_key = os.environ.get("GROQ_API_KEY", "").strip()
        self.or_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
        self.hf_key = os.environ.get("HF_API_KEY", "").strip()
        self.gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()

        if not self.sb_url or not self.sb_key:
            raise RuntimeError("SUPABASE_URL または SUPABASE_KEY が未設定です。")
        self.sb: Client = create_client(self.sb_url, self.sb_key)

    def report_health(self, severity: str, source: str, message: str, code: str = "OK") -> None:
        try:
            self.sb.table("system_health").insert({
                "severity": severity,
                "source_module": source,
                "error_code": code,
                "message": message[:900],
                "resolved": False,
                "created_at": utc_now_iso(),
            }).execute()
        except Exception as e:
            print(f"[HEALTH LOG ERR] {e}")

    def fetch_pending_task(self) -> dict | None:
        res = (
            self.sb.table("research_tasks")
            .select("*")
            .eq("status", "pending")
            .order("priority", desc=True)
            .order("created_at", desc=False)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def run_riemann_calc(self) -> dict:
        if not HAS_MPMATH:
            return {"engine": "fallback", "s": "0.5 + 14.134725i", "zeta_abs": 0.0}
        mp.mp.dps = 30
        t_val = mp.mpf("14.134725141734693") + mp.mpf(str(round(random.uniform(0.0, 100.0), 4)))
        s = mp.mpc("0.5", t_val)
        z = mp.zeta(s)
        return {
            "engine": "mpmath_dps30",
            "s": f"0.5 + {float(t_val):.6f}i",
            "zeta_abs": float(mp.fabs(z)),
            "near_zero": float(mp.fabs(z)) < 1e-6,
        }

    def call_openai_compat(self, url: str, api_key: str, model: str, prompt: str) -> str:
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.4}
        r = requests.post(url, headers=headers, json=body, timeout=45)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        return r.json()["choices"][0]["message"]["content"]

    def call_gemini(self, prompt: str) -> str:
        host = "generativelanguage." + "googleapis." + "com"
        path = "/v1beta/models/gemini-2.5-flash:generateContent?key="
        full_url = "https://" + host + path + self.gemini_key
        r = requests.post(full_url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=45)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]

    def generate_with_multi_ai(self, prompt: str) -> str:
        groq_url = "https://" + "api.groq." + "com/openai/v1/chat/completions"
        or_url = "https://" + "openrouter." + "ai/api/v1/chat/completions"
        hf_url = "https://" + "router.huggingface." + "co/v1/chat/completions"

        providers = []
        if self.groq_key:
            providers.append(("Groq", lambda: self.call_openai_compat(groq_url, self.groq_key, "llama-3.3-70b-versatile", prompt)))
        if self.or_key:
            providers.append(("OpenRouter", lambda: self.call_openai_compat(or_url, self.or_key, "openrouter/free", prompt)))
        if self.hf_key:
            providers.append(("HuggingFace", lambda: self.call_openai_compat(hf_url, self.hf_key, "Qwen/Qwen2.5-72B-Instruct", prompt)))
        if self.gemini_key:
            providers.append(("Gemini", lambda: self.call_gemini(prompt)))

        if not providers:
            raise RuntimeError("AI APIキーが1つも設定されていません。")

        errors = []
        for name, fn in providers:
            try:
                text = fn().strip()
                return text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            except Exception as e:
                err_msg = f"{name}失敗: {e}"
                errors.append(err_msg)
                self.report_health("warning", f"ai_{name.lower()}", err_msg, "AI_PROVIDER_WARN")

        fatal_msg = "利用可能な全てのAI APIが失敗しました: " + " | ".join(errors)
        self.report_health("critical", "autonomous_core", fatal_msg, "ALL_AI_FAILED")
        raise RuntimeError(fatal_msg)

    def run_cycle(self) -> None:
        task = self.fetch_pending_task()
        target_title = task["title"] if task else "リーマン予想の臨界線上零点と素数分布の自律探索"
        calc = self.run_riemann_calc()

        prompt = (
            f"テーマ: リーマン予想 / 対象タスク: {target_title}\n"
            f"数値計算結果: {json.dumps(calc, ensure_ascii=False)}\n"
            "以下のJSON形式のみで返答してください:\n"
            '{"hypothesis":"仮説と分析(日本語)","next_task":"次の調査タスク","proposal":"システム自己改善案","confidence":0.45}'
        )
        raw_json = self.generate_with_multi_ai(prompt)
        try:
            parsed = json.loads(raw_json)
        except Exception:
            parsed = {"hypothesis": raw_json[:400], "next_task": "数値探索の継続", "proposal": "", "confidence": 0.3}

        if task:
            self.sb.table("research_tasks").update({
                "status": "completed",
                "plan_json": calc,
                "result_summary": str(parsed.get("hypothesis", ""))[:800],
                "confidence_score": float(parsed.get("confidence", 0.4)),
                "updated_at": utc_now_iso(),
            }).eq("id", task["id"]).execute()
        else:
            self.sb.table("research_tasks").insert({
                "title": str(parsed.get("next_task", target_title))[:200],
                "category": "riemann_math",
                "status": "completed",
                "plan_json": calc,
                "result_summary": str(parsed.get("hypothesis", ""))[:800],
                "confidence_score": float(parsed.get("confidence", 0.4)),
                "verified": False,
                "created_at": utc_now_iso(),
                "updated_at": utc_now_iso(),
            }).execute()

        self.sb.table("research_memory").insert({
            "memory_type": "counterexample_check",
            "title": f"Check: {calc.get('s')}",
            "content": json.dumps({"calc": calc, "ai": parsed}, ensure_ascii=False),
            "tags": ["riemann", "multi_ai", "unverified"],
            "created_at": utc_now_iso(),
        }).execute()

        if parsed.get("proposal"):
            self.sb.table("research_tasks").insert({
                "title": f"[自己拡張案] {str(parsed['proposal'])[:160]}",
                "category": "self_expand",
                "status": "needs_approval",
                "priority": 7,
                "result_summary": "ダッシュボードから承認・拒否を選択できます。",
                "created_at": utc_now_iso(),
                "updated_at": utc_now_iso(),
            }).execute()

        self.report_health("info", "autonomous_core", "マルチAI自律サイクルが正常完了しました。", "CYCLE_OK")

if __name__ == "__main__":
    try:
        MultiAiRiemannEngine().run_cycle()
    except Exception as exc:
        print(traceback.format_exc())
        raise
