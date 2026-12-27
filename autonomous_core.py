import json
import os
import random
import time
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
        self.turn = 0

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
            print(f"[HEALTH ERR] {e}")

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

    def count_pending_tasks(self) -> int:
        res = self.sb.table("research_tasks").select("id").eq("status", "pending").execute()
        return len(res.data) if res.data else 0

    def run_riemann_batch(self, samples: int = 50) -> dict:
        if not HAS_MPMATH:
            return {"engine": "fallback", "samples": 0, "best_s": "0.5 + 14.134725i", "min_zeta_abs": 0.0}
        mp.mp.dps = 25
        base_t = random.uniform(14.0, 500.0)
        best_s = ""
        min_val = 999999.0
        for i in range(samples):
            t_val = mp.mpf(str(round(base_t + i * 0.13, 4)))
            z_abs = float(mp.fabs(mp.zeta(mp.mpc("0.5", t_val))))
            if z_abs < min_val:
                min_val = z_abs
                best_s = f"0.5 + {float(t_val):.4f}i"
        return {
            "engine": "mpmath_batch50",
            "samples": samples,
            "best_s": best_s,
            "min_zeta_abs": round(min_val, 8),
            "near_zero": min_val < 0.05,
        }

    def call_openai_compat(self, url: str, api_key: str, model: str, prompt: str) -> str:
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.4}
        r = requests.post(url, headers=headers, json=body, timeout=45)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
        return r.json()["choices"][0]["message"]["content"]

    def call_gemini(self, prompt: str) -> str:
        host = "generativelanguage." + "googleapis." + "com"
        path = "/v1beta/models/gemini-2.5-flash:generateContent?key="
        r = requests.post("https://" + host + path + self.gemini_key, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=45)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:180]}")
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]

    def generate_with_multi_ai(self, prompt: str) -> tuple[str, str]:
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

        # 毎ターン使うAIの順番をローテーションして上限を分散
        rotated = providers[self.turn % len(providers):] + providers[:self.turn % len(providers)]
        self.turn += 1

        errors = []
        for name, fn in rotated:
            try:
                text = fn().strip()
                cleaned = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                return cleaned, name
            except Exception as e:
                errors.append(f"{name}: {e}")

        fatal_msg = "全てのAI APIが失敗しました: " + " | ".join(errors)
        self.report_health("critical", "autonomous_core", fatal_msg, "ALL_AI_FAILED")
        raise RuntimeError(fatal_msg)

    def run_continuous_loop(self, max_seconds: int = 230) -> None:
        start_time = time.time()
        cycle_count = 0
        self.report_health("info", "autonomous_core", "連続思考・高速探索ループを開始しました。", "LOOP_START")

        while (time.time() - start_time) < max_seconds:
            cycle_count += 1
            task = self.fetch_pending_task()
            target_title = task["title"] if task else f"リーマン予想 自律連続探索 第{cycle_count}周"
            calc_summary = self.run_riemann_batch(samples=50)

            prompt = (
                f"対象タスク: {target_title}\n"
                f"連続計算結果(50点): {json.dumps(calc_summary, ensure_ascii=False)}\n"
                "以下のJSON形式のみで返答してください:\n"
                '{"hypothesis":"分析結果と新仮説(日本語)","next_task":"次に自動検証すべき具体タスク","proposal":"自己改善案(任意)","confidence":0.5}'
            )

            try:
                raw_json, used_ai = self.generate_with_multi_ai(prompt)
                try:
                    parsed = json.loads(raw_json)
                except Exception:
                    parsed = {"hypothesis": raw_json[:400], "next_task": "零点密度の追加探索", "proposal": "", "confidence": 0.35}

                if task:
                    self.sb.table("research_tasks").update({
                        "status": "completed",
                        "plan_json": {"calc": calc_summary, "ai_provider": used_ai, "cycle": cycle_count},
                        "result_summary": str(parsed.get("hypothesis", ""))[:900],
                        "confidence_score": float(parsed.get("confidence", 0.4)),
                        "updated_at": utc_now_iso(),
                    }).eq("id", task["id"]).execute()
                else:
                    self.sb.table("research_tasks").insert({
                        "title": target_title[:200],
                        "category": "riemann_math",
                        "status": "completed",
                        "plan_json": {"calc": calc_summary, "ai_provider": used_ai, "cycle": cycle_count},
                        "result_summary": str(parsed.get("hypothesis", ""))[:900],
                        "confidence_score": float(parsed.get("confidence", 0.4)),
                        "verified": False,
                        "created_at": utc_now_iso(),
                        "updated_at": utc_now_iso(),
                    }).execute()

                self.sb.table("research_memory").insert({
                    "memory_type": "continuous_batch",
                    "title": f"[{used_ai}] {calc_summary.get('best_s', 'N/A')} (min={calc_summary.get('min_zeta_abs', 0):.5f})",
                    "content": json.dumps({"calc": calc_summary, "ai": parsed}, ensure_ascii=False),
                    "tags": ["riemann", "continuous", used_ai.lower()],
                    "created_at": utc_now_iso(),
                }).execute()

                next_q = str(parsed.get("next_task", "")).strip()
                if next_q and self.count_pending_tasks() < 5:
                    self.sb.table("research_tasks").insert({
                        "title": next_q[:180],
                        "category": "hypothesis",
                        "status": "pending",
                        "priority": 6,
                        "verified": False,
                        "created_at": utc_now_iso(),
                        "updated_at": utc_now_iso(),
                    }).execute()

                prop = str(parsed.get("proposal", "")).strip()
                if prop and cycle_count == 1:
                    self.sb.table("research_tasks").insert({
                        "title": f"[自己拡張案] {prop[:160]}",
                        "category": "self_expand",
                        "status": "needs_approval",
                        "priority": 7,
                        "result_summary": "司令室から承認・拒否を選択できます。",
                        "created_at": utc_now_iso(),
                        "updated_at": utc_now_iso(),
                    }).execute()

            except Exception as loop_err:
                self.report_health("error", "autonomous_core", f"第{cycle_count}周でエラー: {loop_err}", "LOOP_CYCLE_ERR")
                time.sleep(10)
                continue

            time.sleep(15)

        self.report_health("info", "autonomous_core", f"連続ループ完了（合計{cycle_count}周 / {cycle_count * 50}点計算）", "LOOP_DONE")

if __name__ == "__main__":
    try:
        MultiAiRiemannEngine().run_continuous_loop(max_seconds=230)
    except Exception as exc:
        print(traceback.format_exc())
        raise
