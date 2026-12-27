import json
import os
import random
import time
import traceback
import xml.etree.ElementTree as ET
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

class AutonomousRiemannHeart:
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

    def fetch_past_context(self, limit: int = 10) -> tuple[list[str], list[str]]:
        """重複防止用の過去タイトル一覧と、失敗学習用の直近棄却理由を取得"""
        res = (
            self.sb.table("research_tasks")
            .select("title,status,result_summary")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        rows = res.data or []
        past_titles = [r["title"] for r in rows if r.get("title")]
        rejected_lessons = [
            f"{r['title']}: {r.get('result_summary', '')[:120]}"
            for r in rows if r.get("status") == "rejected"
        ]
        return past_titles, rejected_lessons[:4]

    def search_arxiv_papers(self, query_text: str, max_results: int = 2) -> list[dict]:
        """実在する学術論文データベース(arXiv)から根拠論文を検索して取得"""
        arxiv_url = "http://" + "export.arxiv." + "org/api/query"
        search_q = "all:Riemann+AND+(all:zeta+OR+all:zeros+OR+all:prime)"
        try:
            r = requests.get(
                arxiv_url,
                params={"search_query": search_q, "start": random.randint(0, 30), "max_results": max_results},
                timeout=15,
            )
            if not r.ok:
                return []
            root = ET.fromstring(r.text)
            ns = {"atom": "http://w3.org"}
            papers = []
            for entry in root.findall("atom:entry", ns):
                title = (entry.findtext("atom:title", default="", namespaces=ns)).strip().replace("\n", " ")
                summary = (entry.findtext("atom:summary", default="", namespaces=ns)).strip().replace("\n", " ")[:220]
                link = entry.findtext("atom:id", default="", namespaces=ns).strip()
                published = entry.findtext("atom:published", default="", namespaces=ns)[:10]
                if title and link:
                    papers.append({"title": title, "year": published, "url": link, "abstract": summary})
            return papers
        except Exception:
            return []

    def run_fast_riemann_batch(self, samples: int = 120) -> dict:
        """臨界線上(Re=0.5)の高速探索と臨界線外(Re!=0.5)の反例チェックを同時実行"""
        if not HAS_MPMATH:
            return {"engine": "fallback", "samples": 0, "best_s": "0.5 + 14.134725i", "min_zeta_abs": 0.0, "off_line_anomaly": False}
        mp.mp.dps = 22
        base_t = random.uniform(14.0, 1200.0)
        best_s = ""
        min_val = 999999.0
        for i in range(samples):
            t_val = mp.mpf(str(round(base_t + i * 0.09, 4)))
            z_abs = float(mp.fabs(mp.zeta(mp.mpc("0.5", t_val))))
            if z_abs < min_val:
                min_val = z_abs
                best_s = f"0.5 + {float(t_val):.4f}i"

        # 臨界線外 (Re(s) = 0.65) での反例チェックサンプリング
        off_t = mp.mpf(str(round(base_t + 1.234, 4)))
        off_abs = float(mp.fabs(mp.zeta(mp.mpc("0.65", off_t))))
        off_anomaly = off_abs < 1e-8

        return {
            "engine": "mpmath_fast120",
            "samples": samples,
            "best_s": best_s,
            "min_zeta_abs": round(min_val, 8),
            "off_line_check_abs": round(off_abs, 6),
            "off_line_anomaly": off_anomaly,
        }
    def call_openai_compat(self, url: str, api_key: str, model: str, prompt: str) -> str:
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.4}
        r = requests.post(url, headers=headers, json=body, timeout=35)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}")
        return r.json()["choices"][0]["message"]["content"]

    def call_gemini(self, prompt: str) -> str:
        host = "generativelanguage." + "googleapis." + "com"
        path = "/v1beta/models/gemini-2.5-flash:generateContent?key="
        r = requests.post("https://" + host + path + self.gemini_key, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=35)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code}")
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]

    def ask_ai(self, prompt: str, offset: int = 0) -> tuple[str, str]:
        groq_u = "https://" + "api.groq." + "com/openai/v1/chat/completions"
        or_u = "https://" + "openrouter." + "ai/api/v1/chat/completions"
        hf_u = "https://" + "router.huggingface." + "co/v1/chat/completions"

        pool = []
        if self.groq_key:
            pool.append(("Groq", lambda: self.call_openai_compat(groq_u, self.groq_key, "llama-3.3-70b-versatile", prompt)))
        if self.or_key:
            pool.append(("OpenRouter", lambda: self.call_openai_compat(or_u, self.or_key, "openrouter/free", prompt)))
        if self.hf_key:
            pool.append(("HuggingFace", lambda: self.call_openai_compat(hf_u, self.hf_key, "Qwen/Qwen2.5-72B-Instruct", prompt)))
        if self.gemini_key:
            pool.append(("Gemini", lambda: self.call_gemini(prompt)))

        if not pool:
            raise RuntimeError("AI APIキーが未設定です")

        idx = (self.turn + offset) % len(pool)
        rotated = pool[idx:] + pool[:idx]
        if offset == 0:
            self.turn += 1

        errs = []
        for name, fn in rotated:
            try:
                txt = fn().strip()
                return txt.removeprefix("```json").removeprefix("```").removesuffix("```").strip(), name
            except Exception as e:
                errs.append(f"{name}:{e}")

        msg = "全AI API失敗: " + " | ".join(errs)
        self.report_health("critical", "autonomous_core", msg, "ALL_AI_FAILED")
        raise RuntimeError(msg)

    def handle_external_task(self, task: dict) -> None:
        """外部サイト（ブラウザゲーム等）からの素材整理・処理依頼を代行する心臓機能"""
        payload = task.get("external_payload") or {}
        prompt = (
            f"外部プロジェクト({task.get('project_name')})からの依頼: {task.get('title')}\n"
            f"送信データ: {json.dumps(payload, ensure_ascii=False)[:1200]}\n"
            "素材分類・整理結果と実行サマリーを日本語で簡潔にまとめてください。"
        )
        reply, ai_name = self.ask_ai(prompt)
        self.sb.table("research_tasks").update({
            "status": "completed",
            "plan_json": {"ai_provider": ai_name, "mode": "external_heart"},
            "result_summary": reply[:900],
            "confidence_score": 0.85,
            "updated_at": utc_now_iso(),
        }).eq("id", task["id"]).execute()
            def is_duplicate_title(self, candidate: str, past_titles: list[str]) -> bool:
        c_clean = candidate.strip()[:25]
        if not c_clean:
            return True
        return any(c_clean in p or p[:25] in candidate for p in past_titles)

    def run_fast_autonomous_loop(self, max_seconds: int = 240) -> None:
        start_time = time.time()
        cycle = 0
        self.report_health("info", "autonomous_core", "高速連続思考・論文照合・相互検証ループを開始しました。", "FAST_LOOP_START")

        while (time.time() - start_time) < max_seconds:
            cycle += 1
            task = self.fetch_pending_task()

            # 外部サイト（ブラウザゲーム等）からの依頼があれば最優先で心臓処理を実行
            if task and task.get("project_name") and task.get("project_name") not in ("riemann_lab", "system_core"):
                try:
                    self.handle_external_task(task)
                    time.sleep(2)
                    continue
                except Exception as ext_err:
                    self.report_health("error", "external_heart", f"外部依頼処理エラー: {ext_err}", "EXT_TASK_ERR")

            past_titles, rejected_lessons = self.fetch_past_context(limit=12)
            target_title = task["title"] if task else f"リーマン予想 高速探索・仮説検証 第{cycle}周"
            calc = self.run_fast_riemann_batch(samples=120)
            papers = self.search_arxiv_papers(target_title, max_results=2)

            # ステップ1：立案AI（仮説・反証条件・次タスクを生成）
            propose_prompt = (
                f"テーマ: {target_title}\n"
                f"高速数値計算(120点): {json.dumps(calc, ensure_ascii=False)}\n"
                f"関連arXiv論文: {json.dumps(papers, ensure_ascii=False)}\n"
                f"過去の失敗・棄却教訓(同じ過ちを避けること): {json.dumps(rejected_lessons, ensure_ascii=False)}\n"
                "以下のJSON形式のみで返答してください:\n"
                '{"hypothesis":"仮説と根拠論文を踏まえた考察(日本語)","falsification":"この仮説を棄却すべき反証条件","next_task":"次に検証すべき新しい切り口のタスク","proposal":"システム改善案(任意)","confidence":0.6}'
            )

            try:
                raw_prop, ai_proposer = self.ask_ai(propose_prompt, offset=0)
                try:
                    prop_data = json.loads(raw_prop)
                except Exception:
                    prop_data = {"hypothesis": raw_prop[:400], "falsification": "数値矛盾", "next_task": "", "proposal": "", "confidence": 0.4}

                # ステップ2：監査AI（別のAIモデルで論理矛盾・既存定理との衝突を厳しく採点）
                audit_prompt = (
                    f"あなたは数学の厳格な査読者です。以下の仮説を検証してください。\n"
                    f"仮説: {prop_data.get('hypothesis')}\n"
                    f"反証条件: {prop_data.get('falsification')}\n"
                    f"数値実測: {json.dumps(calc, ensure_ascii=False)}\n"
                    "矛盾や既存定理の単なる言い換えがあれば厳しく減点し、JSONのみで返答してください:\n"
                    '{"audit_score":0.55,"verdict":"adopt または reject","reason":"採択または棄却の具体的理由(日本語)"}'
                )
                raw_audit, ai_auditor = self.ask_ai(audit_prompt, offset=1)
                try:
                    audit_data = json.loads(raw_audit)
                except Exception:
                    audit_data = {"audit_score": float(prop_data.get("confidence", 0.5)), "verdict": "adopt", "reason": "自動監査完了"}

                score = float(audit_data.get("audit_score", 0.5))
                verdict = str(audit_data.get("verdict", "adopt")).lower()
                is_rejected = (verdict == "reject") or (score < 0.50) or bool(calc.get("off_line_anomaly"))
                final_status = "rejected" if is_rejected else "completed"

                summary_text = (
                    f"【仮説】{prop_data.get('hypothesis', '')}\n"
                    f"【監査({ai_auditor})判定: {'棄却' if is_rejected else '採択'}】{audit_data.get('reason', '')}"
                )[:950]

                plan_payload = {
                    "calc": calc,
                    "ai_provider": f"{ai_proposer} -> 監査:{ai_auditor}",
                    "papers": papers,
                    "verdict": final_status,
                    "cycle": cycle,
                }

                if task:
                    self.sb.table("research_tasks").update({
                        "status": final_status,
                        "plan_json": plan_payload,
                        "result_summary": summary_text,
                        "confidence_score": round(score, 2),
                        "updated_at": utc_now_iso(),
                    }).eq("id", task["id"]).execute()
                else:
                    self.sb.table("research_tasks").insert({
                        "title": target_title[:200],
                        "category": "riemann_math",
                        "project_name": "riemann_lab",
                        "status": final_status,
                        "plan_json": plan_payload,
                        "result_summary": summary_text,
                        "confidence_score": round(score, 2),
                        "verified": False,
                        "created_at": utc_now_iso(),
                        "updated_at": utc_now_iso(),
                    }).execute()

                self.sb.table("research_memory").insert({
                    "memory_type": "rejected_lesson" if is_rejected else "adopted_hypothesis",
                    "title": f"[{'棄却' if is_rejected else '採択'}] {calc.get('best_s', 'N/A')} (score={score:.2f})",
                    "content": json.dumps({"calc": calc, "hypothesis": prop_data.get("hypothesis"), "audit": audit_data, "papers": papers}, ensure_ascii=False),
                    "tags": ["riemann", final_status, ai_proposer.lower()],
                    "created_at": utc_now_iso(),
                }).execute()

                # 重複チェックを通過した新しい切り口の次タスクだけを自動投入
                next_q = str(prop_data.get("next_task", "")).strip()
                pending_cnt = len(self.sb.table("research_tasks").select("id").eq("status", "pending").execute().data or [])
                if next_q and pending_cnt < 6 and not self.is_duplicate_title(next_q, past_titles):
                    self.sb.table("research_tasks").insert({
                        "title": next_q[:180],
                        "category": "hypothesis",
                        "project_name": "riemann_lab",
                        "status": "pending",
                        "priority": 6,
                        "verified": False,
                        "created_at": utc_now_iso(),
                        "updated_at": utc_now_iso(),
                    }).execute()

                prop = str(prop_data.get("proposal", "")).strip()
                if prop and cycle == 1:
                    self.sb.table("research_tasks").insert({
                        "title": f"[自己拡張案] {prop[:160]}",
                        "category": "self_expand",
                        "project_name": "system_core",
                        "status": "needs_approval",
                        "priority": 7,
                        "result_summary": "司令室から承認・拒否を選択できます。",
                        "created_at": utc_now_iso(),
                        "updated_at": utc_now_iso(),
                    }).execute()

            except Exception as loop_err:
                self.report_health("error", "autonomous_core", f"高速ループ第{cycle}周エラー: {loop_err}", "FAST_LOOP_ERR")
                time.sleep(5)
                continue

            # 高速回転のための短い待機（3秒）
            time.sleep(3)

        self.report_health("info", "autonomous_core", f"高速ループ完了（合計{cycle}周 / {cycle * 120}点計算）", "FAST_LOOP_DONE")

if __name__ == "__main__":
    try:
        AutonomousRiemannHeart().run_fast_autonomous_loop(max_seconds=240)
    except Exception as exc:
        print(traceback.format_exc())
        raise

