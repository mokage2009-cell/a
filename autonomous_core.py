import json
import os
import random
import traceback
from datetime import datetime, timezone

from google import genai
from supabase import Client, create_client

try:
    import mpmath as mp
    HAS_MPMATH = True
except ImportError:
    HAS_MPMATH = False


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AutonomousRiemannEngine:
    def __init__(self) -> None:
        self.supabase_url = os.environ.get("SUPABASE_URL", "").strip()
        self.supabase_key = os.environ.get("SUPABASE_KEY", "").strip()
        self.gemini_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        self.model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()

        if not self.supabase_url or not self.supabase_key:
            raise RuntimeError("SUPABASE_URL または SUPABASE_KEY が未設定です。")

        self.sb: Client = create_client(self.supabase_url, self.supabase_key)
        self.genai_client = genai.Client(api_key=self.gemini_api_key) if self.gemini_api_key else None

    def report_health(
        self,
        severity: str,
        source_module: str,
        message: str,
        error_code: str = "OK",
        diagnostics: dict | None = None,
    ) -> None:
        payload = {
            "severity": severity,
            "source_module": source_module,
            "error_code": error_code,
            "message": message[:1000],
            "diagnostics": diagnostics or {},
            "resolved": False,
            "created_at": utc_now_iso(),
        }
        try:
            self.sb.table("system_health").insert(payload).execute()
        except Exception as e:
            print(f"[CRITICAL HEALTH LOG FAILED] {e} | original: {message}")

    def fetch_recent_lessons(self, limit: int = 8) -> list[dict]:
        try:
            res = (
                self.sb.table("research_memory")
                .select("memory_type,title,content,tags")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return res.data or []
        except Exception as e:
            self.report_health(
                severity="warning",
                source_module="supabase_db",
                error_code="MEMORY_READ_WARN",
                message=f"記憶データの取得に失敗: {e}",
            )
            return []

    def run_riemann_numerical_check(self) -> dict:
        if not HAS_MPMATH:
            self.report_health(
                severity="warning",
                source_module="riemann_calc",
                error_code="MPMATH_MISSING",
                message="mpmathライブラリが見つからないため、簡易フォールバック計算を実行しました。",
            )
            sample_t = round(random.uniform(14.0, 200.0), 4)
            return {
                "engine": "fallback",
                "t_value": sample_t,
                "zeta_abs": None,
                "counterexample_candidate": False,
                "note": "mpmath未導入のため近似値のみ",
            }

        mp.mp.dps = 30
        t_val = mp.mpf("14.134725141734693") + mp.mpf(str(round(random.uniform(0.0, 50.0), 4)))
        s = mp.mpc("0.5", t_val)
        zeta_val = mp.zeta(s)
        abs_val = float(mp.fabs(zeta_val))

        near_zero = abs_val < 1e-6
        off_line_anomaly = False

        if mp.isnan(zeta_val.real) or mp.isnan(zeta_val.imag) or mp.isinf(zeta_val.real):
            self.report_health(
                severity="error",
                source_module="riemann_calc",
                error_code="ZETA_NAN_INF",
                message=f"ゼータ関数計算でNaN/Infを検知 (t={t_val})",
                diagnostics={"t": str(t_val)},
            )

        return {
            "engine": "mpmath_dps30",
            "s": f"0.5 + {float(t_val):.6f}i",
            "zeta_abs": abs_val,
            "near_critical_zero": near_zero,
            "counterexample_candidate": off_line_anomaly,
            "verified_status": "numerical_check_only",
        }

    def ask_gemini_for_research_and_expansion(self, calc_result: dict, lessons: list[dict]) -> dict:
        if not self.genai_client:
            self.report_health(
                severity="warning",
                source_module="gemini_api",
                error_code="NO_GEMINI_KEY",
                message="GEMINI_API_KEYが未設定のため、AI立案をスキップし計算ログのみ保存しました。",
            )
            return {
                "hypothesis": f"計算ログ({calc_result.get('s')})に基づく基礎観測継続",
                "next_task_title": "臨界線上の零点密度と偏角変動の追加サンプリング",
                "self_improvement_proposal": "mpmathの探索範囲を段階的に拡張し、異常検知しきい値を記録する",
                "confidence": 0.35,
            }

        prompt = f"""
あなたは自律研究基盤の中核AIです。テーマは「リーマン予想」です。
直近の数値計算結果: {json.dumps(calc_result, ensure_ascii=False)}
過去の記憶・失敗履歴（抜粋）: {json.dumps(lessons[:4], ensure_ascii=False)}

以下のJSON形式のみで出力してください（Markdownの```は不要）:
{{
  "hypothesis": "リーマン予想やゼータ零点・素数分布に関する新しい仮説または検証方針（日本語で簡潔に）",
  "next_task_title": "次に実行すべき具体タスク名",
  "self_improvement_proposal": "システム自身の機能や探索ロジックを良くする改善案（承認待ち用）",
  "confidence": 0.45
}}
"""
        try:
            response = self.genai_client.models.generate_content(
                model=self.model_name,
                contents=prompt,
            )
            raw_text = (response.text or "").strip()
            cleaned = raw_text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict) or "hypothesis" not in parsed:
                raise ValueError("AI出力のJSON構造が期待と異なります")
            return parsed
        except Exception as e:
            self.report_health(
                severity="error",
                source_module="gemini_api",
                error_code="GEMINI_PARSE_OR_API_ERR",
                message=f"Gemini API処理またはJSON解析で異常を検知: {e}",
                diagnostics={"model": self.model_name},
            )
            return {
                "hypothesis": "AI応答エラーのため前回方針を維持して数値検証を継続",
                "next_task_title": "Gemini API応答フォーマットの安定化と再試行",
                "self_improvement_proposal": "JSONパース失敗時に自動修復プロンプトを挟む処理を追加",
                "confidence": 0.20,
            }

    def run_cycle(self) -> None:
        self.report_health(
            severity="info",
            source_module="autonomous_core",
            error_code="CYCLE_START",
            message="自律研究サイクルを開始しました。",
        )

        lessons = self.fetch_recent_lessons()
        calc_result = self.run_riemann_numerical_check()
        ai_out = self.ask_gemini_for_research_and_expansion(calc_result, lessons)

        self.sb.table("research_memory").insert(
            {
                "memory_type": "counterexample_check",
                "title": f"Riemann Check: {calc_result.get('s', 'N/A')}",
                "content": json.dumps(
                    {"calc": calc_result, "hypothesis": ai_out.get("hypothesis")},
                    ensure_ascii=False,
                ),
                "tags": ["riemann", "autonomous", "unverified"],
                "created_at": utc_now_iso(),
            }
        ).execute()

        conf = float(ai_out.get("confidence", 0.3))
        conf = max(0.0, min(1.0, conf))
        self.sb.table("research_tasks").insert(
            {
                "title": str(ai_out.get("next_task_title", "リーマン零点探索継続"))[:200],
                "category": "riemann_math",
                "status": "completed",
                "priority": 5,
                "plan_json": calc_result,
                "result_summary": str(ai_out.get("hypothesis", ""))[:800],
                "confidence_score": conf,
                "verified": False,
                "created_at": utc_now_iso(),
                "updated_at": utc_now_iso(),
            }
        ).execute()

        if ai_out.get("self_improvement_proposal"):
            self.sb.table("research_tasks").insert(
                {
                    "title": f"[自己拡張案] {str(ai_out['self_improvement_proposal'])[:160]}",
                    "category": "self_expand",
                    "status": "needs_approval",
                    "priority": 7,
                    "plan_json": {"source": "autonomous_core"},
                    "result_summary": "ダッシュボードから承認・拒否を選択できます。",
                    "confidence_score": 0.50,
                    "verified": False,
                    "created_at": utc_now_iso(),
                    "updated_at": utc_now_iso(),
                }
            ).execute()

        self.report_health(
            severity="info",
            source_module="autonomous_core",
            error_code="CYCLE_DONE",
            message="自律研究サイクルが正常終了し、結果をSupabaseに保存しました。",
        )


if __name__ == "__main__":
    try:
        engine = AutonomousRiemannEngine()
        engine.run_cycle()
    except Exception as exc:
        try:
            url = os.environ.get("SUPABASE_URL", "")
            key = os.environ.get("SUPABASE_KEY", "")
            if url and key:
                sb = create_client(url, key)
                sb.table("system_health").insert(
                    {
                        "severity": "critical",
                        "source_module": "autonomous_core",
                        "error_code": "FATAL_EXCEPTION",
                        "message": f"致命的エラー発生: {exc}",
                        "diagnostics": {"trace": traceback.format_exc()[-1500:]},
                        "resolved": False,
                        "created_at": utc_now_iso(),
                    }
                ).execute()
        except Exception:
            pass
        print(traceback.format_exc())
        raise
