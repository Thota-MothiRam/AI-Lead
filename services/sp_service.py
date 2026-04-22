

## sp_service.py
import json
import time
from sqlalchemy import text
from database import engine
from logger import setup_logging

trace = setup_logging("sp_service")
trace.info("sp_service.py loaded — get_full_lead_details ready")


def get_full_lead_details(lead_id: int):
    """
    Execute stored procedure AI_GetAllLeadDetails and fetch multiple result sets.
    Returns a list of lists (one per result set), or empty list on failure.
    """
    trace.info(f"get_full_lead_details called | lead_id={lead_id}")
    start = time.time()

    if lead_id is None:
        trace.error("get_full_lead_details | lead_id is None — aborting SP call")
        return []

    results = []
    cursor = None
    result_set_index = 0

    try:
        with engine.connect() as conn:
            trace.info(f"get_full_lead_details | acquiring raw DBAPI connection | lead_id={lead_id}")
            raw_conn = conn.connection
            cursor = raw_conn.cursor()

            trace.info(f"get_full_lead_details | executing SP: EXEC AI_GetAllLeadDetails {lead_id}")
            sp_start = time.time()
            cursor.execute("EXEC AI_GetAllLeadDetails ?", lead_id)
            sp_elapsed = round(time.time() - sp_start, 3)
            trace.info(f"get_full_lead_details | SP executed | lead_id={lead_id} | elapsed={sp_elapsed}s")

            trace.info("get_full_lead_details | beginning result set iteration")
            while True:
                if cursor.description:
                    columns = [col[0] for col in cursor.description]
                    rows = cursor.fetchall()
                    table_data = [dict(zip(columns, row)) for row in rows]
                    results.append(table_data)

                    trace.info(
                        f"get_full_lead_details | result_set={result_set_index} | "
                        f"columns={columns} | rows={len(table_data)} | lead_id={lead_id}"
                    )
                    result_set_index += 1
                else:
                    trace.info(
                        f"get_full_lead_details | result_set={result_set_index} has no description "
                        f"(non-SELECT result, e.g. rowcount) — skipping | lead_id={lead_id}"
                    )

                has_next = cursor.nextset()
                if not has_next:
                    trace.info(f"get_full_lead_details | no more result sets | lead_id={lead_id}")
                    break

            total_elapsed = round(time.time() - start, 3)

            if not results:
                trace.warning(
                    f"get_full_lead_details | SP returned 0 result sets | "
                    f"lead_id={lead_id} | total_elapsed={total_elapsed}s"
                )
            else:
                row_counts = [len(rs) for rs in results]
                trace.info(
                    f"get_full_lead_details | complete | lead_id={lead_id} | "
                    f"result_sets={len(results)} | rows_per_set={row_counts} | "
                    f"total_elapsed={total_elapsed}s"
                )

            return results

    except Exception as e:
        elapsed = round(time.time() - start, 3)
        trace.error(
            f"get_full_lead_details | SP execution failed | lead_id={lead_id} | "
            f"elapsed={elapsed}s | error={e}",
            exc_info=True
        )
        return []

    finally:
        if cursor:
            try:
                cursor.close()
                trace.info(f"get_full_lead_details | cursor closed | lead_id={lead_id}")
            except Exception as e:
                trace.warning(
                    f"get_full_lead_details | failed to close cursor cleanly | "
                    f"lead_id={lead_id} | error={e}"
                )


def get_sales_pivot_by_state(state_code: str = None):
    """
    Execute stored procedure AI_GetSalesPivotByState.
    Optionally filter by state code (e.g., NC, ON).
    Returns list of dicts.
    """
    trace.info(f"get_sales_pivot_by_state called | state_code={state_code}")
    start = time.time()

    results = []
    cursor = None

    try:
        with engine.connect() as conn:
            raw_conn = conn.connection
            cursor = raw_conn.cursor()

            trace.info("Executing SP: AI_GetSalesPivotByState")

            if state_code:
                cursor.execute("EXEC AI_GetSalesPivotByState ?", state_code)
            else:
                cursor.execute("EXEC AI_GetSalesPivotByState")

            if cursor.description:
                columns = [col[0] for col in cursor.description]
                rows = cursor.fetchall()
                results = [dict(zip(columns, row)) for row in rows]

            trace.info(
                f"get_sales_pivot_by_state completed | rows={len(results)} | "
                f"elapsed={round(time.time() - start, 3)}s"
            )

            return results

    except Exception as e:
        trace.error(
            f"get_sales_pivot_by_state failed | error={e}",
            exc_info=True
        )
        return []

    finally:
        if cursor:
            cursor.close()


def get_lead_analysis_data(lead_id: int = None):
    trace.info(f"get_lead_analysis_data called | lead_id={lead_id}")
    start = time.time()

    results = []
    cursor = None

    try:
        with engine.connect() as conn:
            raw_conn = conn.connection
            cursor = raw_conn.cursor()

            # ✅ SWITCH BASED ON lead_id
            if lead_id:
                trace.info("Executing SP: AI_GetLeadAnalysis_ById")
                cursor.execute("EXEC AI_GetLeadAnalysis_ById ?", lead_id)
            else:
                trace.info("Executing SP: AI_GetLeadAnalysis")
                cursor.execute("EXEC AI_GetLeadAnalysis")

            if cursor.description:
                columns = [col[0] for col in cursor.description]
                rows = cursor.fetchall()

                results = [dict(zip(columns, row)) for row in rows]

                trace.info(
                    f"get_lead_analysis_data | rows={len(results)} | columns={columns}"
                )
            else:
                trace.warning("No result set returned")

            trace.info(
                f"completed | elapsed={round(time.time() - start, 3)}s"
            )

            return results

    except Exception as e:
        trace.error("SP execution failed", exc_info=True)
        return []

    finally:
        if cursor:
            cursor.close()



def get_lead_analysis_by_score(lead_score=None, operator=None):
    trace.info(f"Leadscore SP | score={lead_score} | op={operator}")

    try:
        with engine.connect() as conn:
            cursor = conn.connection.cursor()

            cursor.execute(
                "EXEC AI_GetLeadAnalysis_ByLeadscore_Flex ?, ?",
                lead_score,
                operator
            )

            if cursor.description:
                cols = [c[0] for c in cursor.description]
                rows = cursor.fetchall()
                return [dict(zip(cols, r)) for r in rows]

            return []

    except Exception as e:
        trace.error("Leadscore SP failed", exc_info=True)
        return []



def get_lead_count_by_month_data(month: int, year: int):
    trace.info(f"get_lead_count_by_month_data called | month={month}, year={year}")
    start = time.time()

    result = None
    cursor = None

    try:
        with engine.connect() as conn:
            raw_conn = conn.connection
            cursor = raw_conn.cursor()

            # ✅ CALL NEW SP
            trace.info("Executing SP: AI_GetLeadCount_ByMonth")
            cursor.execute("EXEC AI_GetLeadCount_ByMonth ?, ?", month, year)

            if cursor.description:
                columns = [col[0] for col in cursor.description]
                row = cursor.fetchone()

                if row:
                    result = dict(zip(columns, row))
                    trace.info(f"Result: {result}")
                else:
                    trace.warning("No data returned")

            else:
                trace.warning("No result set returned")

            trace.info(f"completed | elapsed={round(time.time() - start, 3)}s")

            return result

    except Exception as e:
        trace.error("SP execution failed", exc_info=True)
        return None

    finally:
        if cursor:
            cursor.close()



