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

class AutonomousHeartEngine:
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

    def fetch_next_pending_task(self) -> dict | None:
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

    def run_batch_riemann_calc(self, samples: int = 25) -> dict:
        if not HAS_MPMATH:
            return {"engine": "fallback", "samples": 0, "best_s": "0.5 + 14.134725i", "min_zeta": 0.0}
        mp.mp.dps = 25
        base_t = random.uniform(14.0, 500.0)
        best_s = ""
        min_val = 999999.0
        for i in range(samples):
            t_val = mp.mpf(str(round(base_t + i * 0.17, 4)))
            z_abs = float(mp.fabs(mp.zeta(mp.mpc("0.5", t_val))))
            if z_abs < min_val:
                min_val = z_abs
                best_s = f"0.5 + {float(t_val):.4f}i"
        return {
            "engine": "mpmath_batch25",
            "samples": samples,
            "best_s": best_s,
            "min_zeta": round(min_val, 8),
            "near_zero": min_val < 0.05,
        }
                try:
            self.sb.table("research_tasks").insert(payload).execute()
        except Exception as e:
            self.report_health("warning", "supabase_db", f"タスク登録エラー: {e}", "TASK_INSERT_WARN")

    def run_continuous_loop(self, max_seconds: int = 230) -> None:
        start_time = time.time()
        cycle_count = 0
        self.report_health("info", "autonomous_core", "連続思考・高速探索ループを開始しました。", "LOOP_START")

        while (time.time() - start_time) < max_seconds:
            cycle_count += 1
            task = self.fetch_pending_task()
            target_title = task["title"] if task else f"リーマン予想 自律連続探索 第{cycle_count}周"
            project_name = task.get("project_name", "riemann_lab") if task else "riemann_lab"

            # 1回の思考サイクルにつき50点を高速計算
            calc_summary = self.run_riemann_batch(samples=50)

            prompt = (
                f"プロジェクト: {project_name} / 対象タスク: {target_title}\n"
                f"連続計算結果(50点バッチ): {json.dumps(calc_summary, ensure_ascii=False)}\n"
                "以下のJSON形式のみで返答してください:\n"
                '{"hypothesis":"分析結果と新仮説(日本語)","next_task":"次に自動検証すべき具体タスク","proposal":"自己改善案(任意)","confidence":0.5}'
            )

            try:
                raw_json, used_ai = self.generate_with_multi_ai(prompt)
                try:
                    parsed = json.loads(raw_json)
                except Exception:
                    parsed = {"hypothesis": raw_json[:400], "next_task": "零点密度の追加探索", "proposal": "", "confidence": 0.35}

                # タスクごとの個別結果を保存（完了または新規自律タスクとして記録）
                if task:
                    self.sb.table("research_tasks").update({
                        "status": "completed",
                        "plan_json": {"calc": calc_summary, "ai_provider": used_ai, "cycle": cycle_count},
                        "result_summary": str(parsed.get("hypothesis", ""))[:900],
                        "confidence_score": float(parsed.get("confidence", 0.4)),
                        "updated_at": utc_now_iso(),
                    }).eq("id", task["id"]).execute()
                else:
                    self.save_task_record(
                        title=target_title,
                        category="riemann_math",
                        status="completed",
                        summary=str(parsed.get("hypothesis", ""))[:900],
                        plan_json={"calc": calc_summary, "ai_provider": used_ai, "cycle": cycle_count},
                        confidence=float(parsed.get("confidence", 0.4)),
                        project_name=project_name,
                    )

                # 長期記憶に蓄積
                self.sb.table("research_memory").insert({
                    "memory_type": "continuous_batch",
                    "title": f"[{used_ai}] {calc_summary.get('best_s', 'N/A')} (min={calc_summary.get('min_zeta_abs', 0):.5f})",
                    "content": json.dumps({"calc": calc_summary, "ai": parsed}, ensure_ascii=False),
                    "tags": ["riemann", "continuous", used_ai.lower()],
                    "created_at": utc_now_iso(),
                }).execute()

                # AIが自ら立案した「次のタスク」を待機キューに自動投入（思考の連鎖）
                next_q = str(parsed.get("next_task", "")).strip()
                if next_q and len(self.fetch_all_pending_titles()) < 5:
                    self.save_task_record(
                        title=next_q[:180],
                        category="hypothesis",
                        status="pending",
                        summary="",
                        plan_json={"parent_cycle": cycle_count},
                        confidence=0.0,
                        project_name="riemann_lab",
                    )

                # 自己拡張案があれば承認待ちキューへ
                prop = str(parsed.get("proposal", "")).strip()
                if prop and cycle_count == 1:
                    self.save_task_record(
                        title=f"[自己拡張案] {prop[:160]}",
                        category="self_expand",
                        status="needs_approval",
                        summary="ダッシュボードの司令室から承認・拒否を選択できます。",
                        plan_json={"source": used_ai},
                        confidence=0.5,
                        project_name="system_core",
                    )

            except Exception as loop_err:
                self.report_health("error", "autonomous_core", f"連続ループ第{cycle_count}周でエラー: {loop_err}", "LOOP_CYCLE_ERR")
                time.sleep(10)
                continue

            # APIレート制限を避けつつ絶え間なく回すための短いインターバル（15秒）
            time.sleep(15)

        self.report_health("info", "autonomous_core", f"連続ループ完了（合計{cycle_count}サイクル / {cycle_count * 50}点計算）", "LOOP_DONE")

if __name__ == "__main__":
    try:
        MultiAiRiemannEngine().run_continuous_loop(max_seconds=230)
    except Exception as exc:
        print(traceback.format_exc())
        raise

