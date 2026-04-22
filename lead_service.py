##lead_service.py

from database import engine, Lead
from sqlalchemy import select, update
from logger import setup_logging

trace = setup_logging("LeadService")


class LeadService:

    def _map_row_to_dict(self, row):
        return {
            "LeadAnalysis_id": row.get('LeadAnalysis_id'),
            "first_name": row.get('first_name') or '',
            "last_name": row.get('last_name') or '',
            "JobTitle": row.get('JobTitle') or 'N/A',
            "Truck_of_interest": row.get('Truck_of_interest') or 'N/A',
            "State": row.get('State') or 'N/A',
            "Zip_Code": row.get('Zip_Code') or 'N/A',
            "Status": row.get('Status') or 'Pending',
            "Leadscore": row.get('Leadscore') or 0,
            "Email": row.get('Email') or 'N/A',
            "Phone": row.get('Phone') or 'N/A',
            "CompanyName": row.get('CompanyName') or 'N/A',
            "comments": row.get('comments') or 'N/A',
            "Population_Served": row.get('Population_Served') or 'N/A',
            "pdflink": row.get('pdflink') or '',
            "AI_Fraud_Status": row.get('AI_Fraud_Status') or 'N/A',
            "AI_Reason": row.get('AI_Reason') or 'N/A',
            "Reason_lead_is_denied": row.get('Reason_Lead_is_denied') or 'N/A',
            "Approved_By": row.get('StatusDoneBy') or 'N/A',
            "modifiedon": str(row.get('modifiedon')) if row.get('modifiedon') else 'N/A',
            "created_at": row.get('createdon').strftime('%Y-%m-%d %H:%M:%S') if row.get('createdon') else 'N/A',
            "StatusUpdatedOn": row.get('StatusUpdatedOn').strftime('%Y-%m-%d %H:%M:%S') if row.get('StatusUpdatedOn') else 'N/A'
            
        }

    def fetch_lead_by_id(self, lead_id):
        try:
            with engine.connect() as conn:
                stmt = select(Lead).where(Lead.c.LeadAnalysis_id == lead_id)
                result = conn.execute(stmt).mappings().first()
                if not result:
                    return None
                return self._map_row_to_dict(result)
        except Exception as e:
            trace.error(f"SQLAlchemy fetch_lead_by_id Error: {e}")
            return None


    def fetch_and_flatten_leads(self):
        try:
            with engine.connect() as conn:
                stmt = select(Lead)
                result = conn.execute(stmt).mappings().all()
                return [self._map_row_to_dict(row) for row in result]
        except Exception as e:
            trace.error(f"SQLAlchemy Fetch Error: {e}")
            return []

    def update_lead_status(self, LeadAnalysis_id, status, denial_reason=None, comment="", approved_by=None):

        try:
            with engine.begin() as conn:

                stmt = (
                    update(Lead)
                    .where(Lead.c.LeadAnalysis_id == LeadAnalysis_id)
                    .values(
                        Status=status,
                        Reason_Lead_is_denied=denial_reason,
                        comments=comment,
                        StatusDoneBy=approved_by
                    )
                )

                result = conn.execute(stmt)

                return result.rowcount > 0

        except Exception as e:
            trace.error(f"SQLAlchemy Update Error: {e}")
            return False


    def get_lead_by_name(self, first_name=None, last_name=None):
        try:
            with engine.begin() as conn:
                stmt = select(Lead)

                conditions = []

                if first_name:
                    conditions.append(
                        Lead.c.first_name.ilike(f"{first_name.strip()}%")
                    )

                if last_name:
                    conditions.append(
                        Lead.c.last_name.ilike(f"{last_name.strip()}%")
                    )

                if not conditions:
                    return None

                stmt = stmt.where(*conditions).limit(1)

                row = conn.execute(stmt).first()

                if not row:
                    return None

                return self._map_row_to_dict(dict(row._mapping))

        except Exception as e:
            trace.error(f"get_lead_by_name error: {e}", exc_info=True)
            return None


