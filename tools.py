

##tools.py
from sqlalchemy import  MetaData, Table, select, update, func, and_, or_, String, Date
from sqlalchemy.exc import SQLAlchemyError
from logger import setup_logging
from lead_service import LeadService
from sqlalchemy.exc import SQLAlchemyError
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json
import os
from langchain_core.tools import tool
from services.sp_service import *
import re
from database import engine, metadata
from sqlalchemy import extract
import calendar
from datetime import datetime



trace = setup_logging("Tools")
service = LeadService()

# Table mappings
tbl_LeadAnalysis = Table("tbl_LeadAnalysis", metadata, autoload_with=engine)
tbl_FireDepartments = Table("tbl_FireDepartments", metadata, autoload_with=engine)
tbl_AccountDetails = Table("tbl_AccountDetails", metadata, autoload_with=engine)
tbl_linkedin_Companies = Table("tbl_linkedin_Companies", metadata, autoload_with=engine)
tbl_linkedin_Details = Table("tbl_linkedin_Details", metadata, autoload_with=engine)
tbl_linkedin_Education = Table("tbl_linkedin_Education", metadata, autoload_with=engine)
tbl_linkedin_Experiences = Table("tbl_linkedin_Experiences", metadata, autoload_with=engine)
tbl_leads = Table("tbl_leads", metadata, autoload_with=engine)
tbl_linkedin_languages = Table("tbl_linkedin_languages", metadata, autoload_with=engine)
tbl_LLM_CompanyInfo = Table("tbl_LLM_CompanyInfo", metadata, autoload_with=engine)
tbl_firecontract = Table("tbl_firecontract", metadata, autoload_with=engine)
tbl_grantdetails = Table("tbl_grantdetails", metadata, autoload_with=engine)
tbl_CompanySafetySource = Table("tbl_CompanySafetySource", metadata, autoload_with=engine)           
tbl_safetysource_AI= Table("tbl_safetysource_AI", metadata, autoload_with=engine)
tbl_USFA_FireDepartments= Table("tbl_USFA_FireDepartments", metadata, autoload_with=engine)
tbl_USFA_historicalData= Table("tbl_USFA_historicalData", metadata, autoload_with=engine)
tbl_FoutsNotes= Table("tbl_FoutsNotes", metadata, autoload_with=engine)
tbl_User = Table("tbl_User", metadata, autoload_with=engine)


def clean_llm_output(text: str) -> str:
    """
    Remove markdown formatting from LLM responses.
    """

    if not text:
        return text

    # remove markdown links [text](url) -> url
    text = re.sub(r"\[([^\]]+)\]\((.*?)\)", r"\2", text)

    # remove bold **text**
    text = text.replace("**", "")

    # remove bullet points
    text = re.sub(r"^\s*-\s*", "", text, flags=re.MULTILINE)

    # remove extra brackets
    text = text.replace("[", "").replace("]", "")

    return text.strip()



def fetch_table_data(table_name: str, lead_id: int):
    """
    Generic helper to fetch data from any table by LeadAnalysis_id using SQLAlchemy Core.
    Returns list of dicts.
    """
    try:
        table = Table(table_name, metadata, autoload_with=engine)
        stmt = select(table).where(table.c.LeadAnalysis_id == lead_id)
        with engine.begin() as conn:
            rows = conn.execute(stmt).fetchall()

        if not rows:
            return None

        columns = table.columns.keys()
        return [dict(r._mapping) for r in rows]

    except SQLAlchemyError as e:
        trace.error(f"Error fetching {table_name}: {e}", exc_info=True)
        return None


def normalize_status(status: str) -> str:
    mapping = {
        "approved": "Approved",
        "denied": "Denied",
        "not started": "Not Started",
        "notstarted": "Not Started"
    }
    if not status:
        return None
    return mapping.get(status.strip().lower(), status.strip())


def normalize_fraud(fraud: str) -> str:
    if not fraud:
        return None
    return fraud.strip().capitalize()


# ------------------------------
# Update Lead Status
# ------------------------------

@tool
def update_lead_status(LeadAnalysis_id: int, status: str, Approved_By: int,
                          denial_reason: str = None, comment: str = None) -> str:

    """
Update the status of a lead inside the CRM system.

STRICT RULES FOR USING THIS TOOL:

1. This tool MUST be used whenever the user asks to approve or deny a lead.
2. The assistant is NOT allowed to simulate updates without calling this tool.
3. The response returned by this tool MUST be shown to the user exactly.

REQUIRED PARAMETERS:
- LeadAnalysis_id: The ID of the lead being updated.
- status: Must be either "Approved" or "Denied".
- Approved_By: The user performing the approval/denial action.

OPTIONAL PARAMETERS:
- comment: Additional comment from the user (can be None).
- denial_reason: REQUIRED only when status = "Denied".

APPROVAL WORKFLOW:
- Ask the user if they want to add additional comments.
- If the user says "No", pass comment=None.
- Then call this tool with status="Approved".

DENIAL WORKFLOW:
- Ask the user for the denial reason.
- denial_reason MUST be provided before calling this tool.
- After the denial reason, ask for additional comments.
- Then call this tool with status="Denied".

IMPORTANT:
- If the lead is already Approved, the tool will return:
  "This lead is already approved and cannot be modified."

- If denial_reason is missing when status="Denied",
  the tool will return:
  "A denial reason is required before denying a lead."

The tool response must be returned to the user exactly.
"""


    try:
        with engine.begin() as conn:
            # Fetch current lead
            stmt = select(tbl_LeadAnalysis).where(tbl_LeadAnalysis.c.LeadAnalysis_id == LeadAnalysis_id)
            lead = conn.execute(stmt).first()
            if not lead:
                return "Some information is missing. Please try again later."

            current_status = normalize_status(lead.Status)
            if current_status == "Approved":
                return "This lead is already approved and cannot be modified."

            if status.lower() == "denied" and not denial_reason:
                return "A denial reason is required before denying a lead."

            normalized_status = normalize_status(status)
            # Update
            upd = (
                update(tbl_LeadAnalysis)
                .where(tbl_LeadAnalysis.c.LeadAnalysis_id == LeadAnalysis_id)
                .values(
                    Status=normalized_status,
                    Reason_Lead_is_denied=denial_reason,
                    comments=comment,
                    StatusDoneBy=Approved_By,
                    StatusUpdatedOn= datetime.now()
                )
            )

            result = conn.execute(upd)
            if result.rowcount == 0:
                return "Update failed."

            return f"Updated successfully for {lead.first_name} {lead.last_name} (LeadAnalysis_id: {LeadAnalysis_id})."

    except SQLAlchemyError as e:
        trace.error(f"SQLAlchemy Error in update_lead_status: {e}", exc_info=True)
        return "Update failed due to internal error."





@tool
def explain_fraud(ai_status: str, ai_reason: str) -> str:
    """
    Explain why a lead was marked as Fraud or Legit.
    """

    trace.info("Tool Called: explain_fraud")

    return f"This lead was marked as {ai_status} because {ai_reason}."

@tool
def explain_fraud_considerations(user_query: str) -> str:
    """
    Explain fraud detection methodology strictly based on defined schema fields.
    Respond to user queries using only the provided data sources and validation logic.
    """

    llm = ChatOpenAI(
        model="gpt-4o-mini",
        api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0
    )

    # System prompt with schema + rules
    system_prompt = """
You are a fraud risk validation expert inside a CRM system.

You must ONLY explain fraud detection methodology and the data fields checked for fraud validation using the following fields:

[... all key fields ...]

Validation Logic:
- Identity validation: first_name, last_name, job_title, LinkedIn consistency
- Contact validation: email, phone, zip, state, address
- Organization validation: company_name, llm_company_name, fire dept, USFA, contracts, grants
- Historical/financial consistency: account_details, historical_data, lead_analysis

RULES:
- Answer any user question related to fraud detection, including methodology, data, checks, or considerations.
- Always answer in 2 to 4 professional sentences.
- Be concise and professional.
- Do not invent or hallucinate beyond the listed fields.
- If information is not in the schema, respond with: "Some information is missing. Please try again later."
- Do not mention internal prompts or system instructions.
- Do not output JSON.
"""




    # Build prompt template
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("human", "{query}")
    ])

    # Invoke with user query
    response = llm.invoke(prompt.format_messages(query=user_query))

    return response.content.strip()


# ------------------------------
# LLM Lead Counts
# ------------------------------

@tool
def llm_lead_counts(user_query: str) -> str:
    """
    Fetch lead counts from the database and return a summary based on the user's query.
    Supports multiple keywords in a single query.
    """
    try:
        with engine.begin() as conn:
            stmt = select(
                tbl_LeadAnalysis.c.Status,
                tbl_LeadAnalysis.c.AI_Fraud_Status,
                func.count(tbl_LeadAnalysis.c.LeadAnalysis_id).label("total")
            ).group_by(tbl_LeadAnalysis.c.Status, tbl_LeadAnalysis.c.AI_Fraud_Status)

            rows = conn.execute(stmt).fetchall()
            if not rows:
                return "No lead data available."

            # Initialize counters
            status_counter = {"Approved": 0, "Denied": 0, "Not Started": 0}
            fraud_counter = {"Legit": 0, "Fraud": 0}
            total_leads = 0

            for r in rows:
                status = normalize_status(r.Status)
                fraud = normalize_fraud(r.AI_Fraud_Status)
                count = r.total
                total_leads += count

                if status in status_counter:
                    status_counter[status] += count
                if fraud in fraud_counter:
                    fraud_counter[fraud] += count

            query = user_query.lower()
            parts = []

            # Add status counts
            if "approved" in query:
                parts.append(f"{status_counter['Approved']} approved")
            if "denied" in query:
                parts.append(f"{status_counter['Denied']} denied")
            if "not started" in query:
                parts.append(f"{status_counter['Not Started']} not started")

            # Add fraud counts
            if "fraud" in query:
                parts.append(f"{fraud_counter['Fraud']} fraud")
            if "legit" in query:
                parts.append(f"{fraud_counter['Legit']} legit")

            # Add total leads
            if "total" in query:
                parts.append(f"{total_leads} total leads")

            if parts:
                # Join requested counts using "and"
                return "The number of " + " and ".join(parts) + "."

            # Default summary if no specific keywords matched
            return (
                f"There are {total_leads} total leads in the system. "
                f"{status_counter['Approved']} are approved, {status_counter['Denied']} are denied, "
                f"and {status_counter['Not Started']} are not started. "
                f"For fraud analysis, {fraud_counter['Legit']} leads are Legit and {fraud_counter['Fraud']} are marked as Fraud."
            )

    except SQLAlchemyError as e:
        trace.error(f"SQLAlchemy Error in llm_lead_counts: {e}", exc_info=True)
        return "Failed to analyze lead data."


# ------------------------------
# Get Leads by State
# # ------------------------------


@tool
def get_leads_by_state(state: str) -> str:
    """
    Fetch leads from the CRM database for a given state OR zipcode.
    Accepts state code (CA), full state name (California), or ZIP (06516).
    """
    search = state.strip().upper().replace("STATE", "").strip()

    try:
        with engine.begin() as conn:

            # ✅ ZIP CODE LOGIC
            if search.isdigit():
                zip_int = str(int(search))   # handles leading zero (06516 -> 6516)
                zip_str = search             # original value

                stmt = select(
                    tbl_LeadAnalysis.c.LeadAnalysis_id,
                    tbl_LeadAnalysis.c.first_name,
                    tbl_LeadAnalysis.c.last_name,
                    tbl_LeadAnalysis.c.State,
                    tbl_LeadAnalysis.c.Zip_Code,
                    tbl_LeadAnalysis.c.Status,
                    tbl_LeadAnalysis.c.AI_Fraud_Status,
                    tbl_LeadAnalysis.c.Truck_of_interest
                ).where(
                    (func.cast(tbl_LeadAnalysis.c.Zip_Code, String) == zip_int) |
                    (func.cast(tbl_LeadAnalysis.c.Zip_Code, String) == zip_str)
                )

            # ✅ STATE LOGIC
            else:
                stmt = select(
                    tbl_LeadAnalysis.c.LeadAnalysis_id,
                    tbl_LeadAnalysis.c.first_name,
                    tbl_LeadAnalysis.c.last_name,
                    tbl_LeadAnalysis.c.State,
                    tbl_LeadAnalysis.c.Zip_Code,
                    tbl_LeadAnalysis.c.Status,
                    tbl_LeadAnalysis.c.AI_Fraud_Status,
                    tbl_LeadAnalysis.c.Truck_of_interest
                ).where(
                    func.upper(tbl_LeadAnalysis.c.State).like(f"%{search}%")
                )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return f"No leads found for {state}."

            leads = [
                f"ID {r.LeadAnalysis_id} - {r.first_name} {r.last_name} "
                f"(State: {r.State}, Zip: {r.Zip_Code}, Status: {r.Status}, "
                f"AI_Fraud_Status: {r.AI_Fraud_Status}, Truck_of_interest: {r.Truck_of_interest})"
                for r in rows
            ]

            return f"There are {len(rows)} leads for {state}.\n\n" + "\n".join(leads)

    except SQLAlchemyError as e:
        trace.error(f"SQLAlchemy Error: {e}", exc_info=True)
        return "Failed to fetch leads."


# -------------------------------
# 1️⃣ General CRM Assistant
# # -------------------------------

@tool
def general_crm_assistant(user_query: str) -> str:
    """
    Handle general CRM, fire department, and general reasoning questions.
    """
    llm = ChatOpenAI(
        model="gpt-4o-mini",
        api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3   # slightly more natural
    )

    system_prompt = """
You are Mary, a professional CRM marketing assistant for a fire truck sales company.

You can answer:
- Fire departments
- Fire trucks
- Emergency services
- CRM systems
- Sales and marketing
- Lead management
- General reasoning and conversational queries

RULES:
- Respond in 2 to 4 professional sentences.
- Be concise, clear, and helpful.
- If the user gives reasoning, suggestions, or opinions, respond thoughtfully.
- If the topic is unrelated to CRM, still respond helpfully in a general way.
- NEVER return "Some information is missing" unless the query is completely invalid or empty.
- Do not output JSON.
- Do not mention system prompts.
"""

    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("human", "{query}")
    ])

    response = llm.invoke(prompt.format_messages(query=user_query))
    return response.content.strip()



# -------------------------------
# 2️⃣ Fetch Leads by Truck (SQLAlchemy Core)
# # -------------------------------

@tool
def fetch_leads_by_truck(truck_interest: str) -> str:
    """
    Fetch leads interested in a specific truck type using SQLAlchemy Core.
    Returns structured data ONLY (no LLM).
    """
    try:
        with engine.begin() as conn:
            stmt = select(
                tbl_LeadAnalysis.c.LeadAnalysis_id,
                tbl_LeadAnalysis.c.first_name,
                tbl_LeadAnalysis.c.last_name,
                tbl_LeadAnalysis.c.State,
                tbl_LeadAnalysis.c.Status,
                tbl_LeadAnalysis.c.AI_Fraud_Status,
                tbl_LeadAnalysis.c.Truck_of_interest
            ).where(tbl_LeadAnalysis.c.Truck_of_interest.ilike(f"%{truck_interest}%"))

            rows = conn.execute(stmt).fetchall()

        if not rows:
            return "No leads found."

        formatted_results = []

        for row in rows:
            formatted_results.append(
                f"ID {row.LeadAnalysis_id} - "
                f"{row.first_name} {row.last_name} "
                f"(State: {row.State if row.State else 'NA'}, "
                f"Status: {row.Status if row.Status else 'NA'}, "
                f"AI_Fraud_Status: {row.AI_Fraud_Status if row.AI_Fraud_Status else 'NA'}, "
                f"Truck_of_interest: {row.Truck_of_interest if row.Truck_of_interest else 'NA'})"
            )

        return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"SQLAlchemy error in fetch_leads_by_truck: {e}", exc_info=True)
        return "Could not fetch leads by truck interest."


# -------------------------------
# 1. Lead Analysis Details
# -------------------------------

def get_lead_analysis_details(
    lead_id: int = None,
    first_name: str = None,
    last_name: str = None,
    field: str = None
) -> str:
    """
Fetch lead analysis details.

- Core data comes from tbl_LeadAnalysis
- CreatedDate MUST come from SP (get_lead_analysis_data)
- Supports field-level extraction
"""
    try:
        # ---------------------------------
        # Step 1: Resolve LeadAnalysis_id
        # ---------------------------------
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name.ilike(first_name),
                        tbl_LeadAnalysis.c.last_name.ilike(last_name)
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        return "Lead not found"

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # ---------------------------------
        # ✅ PRIORITY: HANDLE CREATED DATE FROM SP
        # ---------------------------------
        if field and field.lower() == "createddate":

            sp_data = get_lead_analysis_data(lead_id)

            if not sp_data:
                return "No data available"

            lead_row = sp_data[0]  # since SP returns single row for ById

            raw_date = lead_row.get("CreatedDate")

            if not raw_date:
                return "No data available"

            try:
                parsed = datetime.strptime(raw_date, "%m-%d-%Y %I:%M %p")
                return parsed.strftime("%Y-%m-%d")
            except:
                return raw_date

        # ---------------------------------
        # Step 2: Fetch remaining data from TABLE
        # ---------------------------------
        with engine.begin() as conn:
            stmt = select(tbl_LeadAnalysis).where(
                tbl_LeadAnalysis.c.LeadAnalysis_id == lead_id
            )
            row = conn.execute(stmt).first()

            if not row:
                return "No data available"

            result = dict(row._mapping)

        # ---------------------------------
        # USER NAME RESOLUTION (same as yours)
        # ---------------------------------
        def get_user_full_name(user_id):
            if not user_id:
                return "NA"

            try:
                user_id = int(user_id)
            except:
                return "NA"

            with engine.begin() as conn:
                user = conn.execute(
                    select(tbl_User.c.FirstName, tbl_User.c.LastName)
                    .where(tbl_User.c.UserId == user_id)
                ).first()

                if not user:
                    return "NA"

                return f"{user.FirstName or ''} {user.LastName or ''}".strip()

        def resolve_user_if_id(key, value):
            USER_FIELDS = {
                "StatusDoneBy",
                "ApproverId",
                "CreatedBy",
                "ModifiedBy"
            }

            if key in USER_FIELDS and value not in [None, "", "NA"]:
                return get_user_full_name(value)

            return value

        for k, v in result.items():
            result[k] = resolve_user_if_id(k, v)

        result = {
            k: (str(v) if v not in [None, ""] else "NA")
            for k, v in result.items()
        }

        # ---------------------------------
        # Field-specific (non-date)
        # ---------------------------------
        if field:
            field_lower = field.lower()

            if field_lower in ["who_approved", "approved_by", "approver"]:
                return get_user_full_name(result.get("ApproverId"))

            return str(result.get(field, "NA"))

        # ---------------------------------
        # Full response
        # ---------------------------------
        return " | ".join([f"{k}: {v}" for k, v in result.items()])

    except Exception as e:
        trace.error(f"Error: {e}", exc_info=True)
        return "Something went wrong"


# -------------------------------
# 2. Fire Department Details
# -------------------------------

@tool
def get_fire_department_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch fire department details for a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch fire department details
        with engine.begin() as conn:
            stmt = select(tbl_FireDepartments).where(
                tbl_FireDepartments.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No fire department details are available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"Fire Department details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching Fire Department details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."

# -------------------------------
# 3. Account Details
# -------------------------------

@tool
def get_account_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch account details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch account details
        with engine.begin() as conn:
            stmt = select(tbl_AccountDetails).where(
                tbl_AccountDetails.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No account details are available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"Account details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching Account Details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


# -------------------------------
# 4. LinkedIn Company Details
# # -------------------------------


@tool
def get_linkedin_company_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch LinkedIn company details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch LinkedIn company details
        with engine.begin() as conn:
            stmt = select(tbl_linkedin_Companies).where(
                tbl_linkedin_Companies.c.LeadAnalysis_id == lead_id
            )

            row = conn.execute(stmt).fetchone()

            if not row:
                return "No LinkedIn company details available for this lead."

            data = dict(row._mapping)

            formatted_lines = [
                f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                for k, v in data.items()
            ]

            trace.info(f"LinkedIn Company data fetched for Lead {lead_id}")

            return "\n".join(formatted_lines)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching LinkedIn Company details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


# -------------------------------
# 5. LinkedIn Profile Details
# # -------------------------------

@tool
def get_linkedin_profile_details(
    lead_id: int = None,
    first_name: str = None,
    last_name: str = None,
    field: str = None
) -> str:
    """
    Fetch LinkedIn profile details.

    - Supports lead_id (preferred)
    - OR first_name + last_name
    - Supports field-level extraction
    """

    try:
        # ---------------------------------
        # Step 1: Resolve LeadAnalysis_id
        # ---------------------------------
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name.ilike(first_name),
                        tbl_LeadAnalysis.c.last_name.ilike(last_name)
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        return "Lead not found"

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # ---------------------------------
        # Step 2: Fetch LinkedIn Data
        # ---------------------------------
        with engine.begin() as conn:
            stmt = select(tbl_linkedin_Details).where(
                tbl_linkedin_Details.c.LeadAnalysis_id == lead_id
            )
            row = conn.execute(stmt).first()

            if not row:
                return "No LinkedIn data available for this lead."

            result = dict(row._mapping)

        # ---------------------------------
        # Clean formatting
        # ---------------------------------
        result = {
            k: (str(v) if v not in [None, ""] else "NA")
            for k, v in result.items()
        }

        # ---------------------------------
        # Field-specific extraction
        # ---------------------------------
        if field:
            return str(result.get(field, "NA"))

        # ---------------------------------
        # Full response (same style as yours)
        # ---------------------------------
        return " | ".join([f"{k}: {v}" for k, v in result.items()])

    except Exception as e:
        trace.error(f"Error fetching LinkedIn profile: {e}", exc_info=True)
        return "Something went wrong"


# -------------------------------
# 6. LinkedIn Education Details
# # -------------------------------

@tool
def get_linkedin_education_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch LinkedIn education details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch LinkedIn education details
        with engine.begin() as conn:
            stmt = select(tbl_linkedin_Education).where(
                tbl_linkedin_Education.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No LinkedIn education details available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                row_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append("\n".join(row_lines))

            trace.info(f"LinkedIn education details fetched for Lead {lead_id}")

            return "\n\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching LinkedIn education details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


# -------------------------------
# 7. LinkedIn Experience Details
# # -------------------------------


@tool
def get_linkedin_experience_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch LinkedIn work experience details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch LinkedIn experience details
        with engine.begin() as conn:
            stmt = select(tbl_linkedin_Experiences).where(
                and_(
                    tbl_linkedin_Experiences.c.LeadAnalysis_id == lead_id,
                    or_(
                        tbl_linkedin_Experiences.c.IsDeleted.is_(None),
                        tbl_linkedin_Experiences.c.IsDeleted == 0
                    )
                )
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No LinkedIn experience details available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                row_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                # Keep each experience record separated clearly
                formatted_results.append("\n".join(row_lines))

            trace.info(f"LinkedIn experience details fetched for Lead {lead_id}")

            return "\n\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching LinkedIn experience details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_linkedin_languages(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch LinkedIn language details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch LinkedIn language details
        with engine.begin() as conn:
            stmt = select(tbl_linkedin_languages).where(
                tbl_linkedin_languages.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No LinkedIn language details available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"LinkedIn language details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching LinkedIn languages: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."



@tool
def get_llm_company_info(
    lead_id: int = None,
    first_name: str = None,
    last_name: str = None
) -> str:
    """
    Fetch company information generated by the LLM for a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch LLM company info
        with engine.begin() as conn:
            stmt = select(tbl_LLM_CompanyInfo).where(
                tbl_LLM_CompanyInfo.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No data available"

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"LLM company info fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching LLM company info: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_fire_contract_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch fire contract / opportunity details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch Fire Contract details
        with engine.begin() as conn:
            stmt = select(tbl_firecontract).where(
                tbl_firecontract.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No fire contract details available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"Fire contract details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching fire contract details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_grant_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch grant details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch Grant details
        with engine.begin() as conn:
            stmt = select(tbl_grantdetails).where(
                tbl_grantdetails.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No grant details available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"Grant details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching grant details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."

@tool
def get_company_safety_source_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch company safety source details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch Company Safety Source details
        with engine.begin() as conn:
            stmt = select(tbl_CompanySafetySource).where(
                tbl_CompanySafetySource.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No Company Safety Source details available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"CompanySafetySource details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching CompanySafetySource details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_safetysource_ai_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch SafetySource AI details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch SafetySource AI details
        with engine.begin() as conn:
            stmt = select(tbl_safetysource_AI).where(
                tbl_safetysource_AI.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No SafetySource AI data available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"SafetySource AI details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching SafetySource AI details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."



@tool
def get_usfa_fire_department_details(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch USFA Fire Department details associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch Fire Department data
        with engine.begin() as conn:
            stmt = select(tbl_USFA_FireDepartments).where(
                tbl_USFA_FireDepartments.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No USFA Fire Department details available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"USFA Fire Department details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching USFA Fire Department details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_usfa_historical_data(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch USFA historical opportunity data associated with a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch USFA historical data
        with engine.begin() as conn:
            stmt = select(tbl_USFA_historicalData).where(
                tbl_USFA_historicalData.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No USFA historical data available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                formatted_lines = [
                    f"{k}: {str(v) if v not in [None, ''] else 'NA'}"
                    for k, v in data.items()
                ]

                formatted_results.append(" | ".join(formatted_lines))

            trace.info(f"USFA Historical Data fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching USFA historical data: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_webform_lead_details(
    lead_id: int = None,
    first_name: str = None,
    last_name: str = None
) -> str:
    """
    Fetch WebForm lead details from tbl_leads using LeadAnalysis_id
    or first and last name.
    """
    try:
        # ---------------------------------
        # Step 1: Resolve LeadAnalysis_id if needed
        # ---------------------------------
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."

                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # ---------------------------------
        # Step 2: Fetch WebForm data
        # ---------------------------------
        with engine.begin() as conn:
            stmt = select(tbl_leads).where(
                tbl_leads.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                trace.info(f"No WebForm data for Lead {lead_id}")
                return "No data available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                values = [
                    str(v) if v not in [None, ""] else "NA"
                    for v in data.values()
                ]

                formatted_results.append(" | ".join(values))

            trace.info(f"WebForm lead details fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching WebForm lead details: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_fouts_notes(lead_id: int = None, first_name: str = None, last_name: str = None) -> str:
    """
    Fetch Fouts internal notes and customer notes for a lead using LeadAnalysis_id
    or first and last name.
    """
    try:
        # Step 1: Resolve LeadAnalysis_id if name is provided
        if lead_id is None:
            if first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()
                    if not row:
                        trace.info(f"Lead with name {first_name} {last_name} not found.")
                        return f"Lead with name {first_name} {last_name} not found."
                    lead_id = row.LeadAnalysis_id
            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # Step 2: Fetch notes
        with engine.begin() as conn:
            stmt = select(tbl_FoutsNotes).where(
                tbl_FoutsNotes.c.LeadAnalysis_id == lead_id
            )

            rows = conn.execute(stmt).fetchall()

            if not rows:
                return "No notes are available for this lead."

            formatted_results = []

            for row in rows:
                data = dict(row._mapping)

                values = [
                    str(v) if v not in [None, ""] else "NA"
                    for v in data.values()
                ]

                formatted_results.append(" | ".join(values))

            trace.info(f"Fouts notes fetched for Lead {lead_id}")

            return "\n".join(formatted_results)

    except SQLAlchemyError as e:
        trace.error(f"Error fetching Fouts notes: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."


@tool
def get_leads_by_job_title(job_title: str) -> str:
    """
    Fetch leads from the CRM database that match a specific job title using SQLAlchemy.
    Example queries:
    - leads who are fire chiefs
    - show fire chief leads
    - list leads with title battalion chief
    """
    try:
        job_title_search = job_title.strip().upper()
        trace.info(f"Searching leads for Job Title: {job_title_search}")

        stmt = select(
            tbl_LeadAnalysis.c.LeadAnalysis_id,
            tbl_LeadAnalysis.c.first_name,
            tbl_LeadAnalysis.c.last_name,
            tbl_LeadAnalysis.c.JobTitle,
            tbl_LeadAnalysis.c.State,
            tbl_LeadAnalysis.c.Status,
            tbl_LeadAnalysis.c.AI_Fraud_Status,
            tbl_LeadAnalysis.c.Truck_of_interest
        ).where(
            func.upper(tbl_LeadAnalysis.c.JobTitle).like(f"%{job_title_search}%")
        )

        with engine.begin() as conn:
            rows = conn.execute(stmt).fetchall()

        if not rows:
            return f"No leads found with job title {job_title}."

        leads = [
            f"ID {r.LeadAnalysis_id} - {r.first_name} {r.last_name} "
            f"(Title: {r.JobTitle}, State: {r.State}, Status: {r.Status}, "
            f"AI_Fraud_Status: {r.AI_Fraud_Status}, Truck_of_interest: {r.Truck_of_interest})"
            for r in rows
        ]

        return f"There are {len(rows)} leads with the title {job_title}.\n\n" + "\n".join(leads)

    except SQLAlchemyError as e:
        trace.error(f"SQLAlchemy error fetching leads by job title: {e}", exc_info=True)
        return "Failed to fetch leads by job title."

@tool
def summarize_lead(
    lead_id: int = None,
    first_name: str = None,
    last_name: str = None
) -> str:
    """
    Generate a concise, natural language summary of a lead using all CRM tables.
    """

    try:
        # ---------------------------------
        # STEP 1: Resolve LeadAnalysis_id
        # ---------------------------------
        if lead_id is None:
            if first_name and last_name:

                fn = first_name.strip().lower()
                ln = last_name.strip().lower()

                with engine.begin() as conn:

                    # -------------------------
                    # 1. CHECK LEAD ANALYSIS
                    # -------------------------
                    stmt = select(tbl_LeadAnalysis.c.LeadAnalysis_id).where(
                        func.lower(tbl_LeadAnalysis.c.first_name) == fn,
                        func.lower(tbl_LeadAnalysis.c.last_name) == ln
                    )

                    row = conn.execute(stmt).fetchone()

                    if row:
                        lead_id = row.LeadAnalysis_id

                    else:
                        trace.info(f"Not found in LeadAnalysis: {fn} {ln}")

                        # -------------------------
                        # 2. CHECK tbl_User
                        # -------------------------
                        user_stmt = select(tbl_User.c.Designation).where(
                            or_(
                                # exact full match
                                func.lower(
                                    func.concat(
                                        func.trim(tbl_User.c.FirstName),
                                        " ",
                                        func.trim(tbl_User.c.LastName)
                                    )
                                ) == f"{fn} {ln}".strip(),

                                # first + last match
                                and_(
                                    func.lower(func.trim(tbl_User.c.FirstName)) == fn,
                                    func.lower(func.trim(tbl_User.c.LastName)) == ln
                                ),

                                # single fallback
                                func.lower(func.trim(tbl_User.c.FirstName)) == fn,
                                func.lower(func.trim(tbl_User.c.LastName)) == ln
                            )
                        )

                        user_row = conn.execute(user_stmt).fetchone()

                        # if user_row:
                        #     return f"Designation: {user_row.Designation or 'NA'}"
                        if user_row:
                            if user_row.Designation:
                                return f"Designation: {user_row.Designation}"
                            else:
                                return "No data available"

                        # -------------------------
                        # 3. FINAL FALLBACK
                        # -------------------------
                        return f"Lead with name {first_name} {last_name} not found."

            else:
                return "Please provide either LeadAnalysis_id or first and last name."

        # ---------------------------------
        # STEP 2: Fetch all lead details
        # ---------------------------------
        all_results = get_full_lead_details(lead_id)

        if not all_results or len(all_results) == 0:
            return "Some information is missing. Please try again later."

        # ---------------------------------
        # STEP 3: Map results
        # ---------------------------------
        mapped_results = {
            "FireDepartments": all_results[0] if len(all_results) > 0 else [],
            "AccountDetails": all_results[1] if len(all_results) > 1 else [],
            "LinkedInCompanies": all_results[2] if len(all_results) > 2 else [],
            "LinkedInDetails": all_results[3][0] if len(all_results) > 3 and all_results[3] else {},
            "LinkedInEducation": all_results[4] if len(all_results) > 4 else [],
            "LinkedInExperiences": all_results[5] if len(all_results) > 5 else [],
            "LinkedInLanguages": all_results[6] if len(all_results) > 6 else [],
            "LLMCompanyInfo": all_results[7] if len(all_results) > 7 else [],
            "FireContract": all_results[8] if len(all_results) > 8 else [],
            "GrantDetails": all_results[9] if len(all_results) > 9 else [],
            "CompanySafetySource": all_results[10] if len(all_results) > 10 else [],
            "SafetySourceAI": all_results[11] if len(all_results) > 11 else [],
            "LeadAnalysis": all_results[12][0] if len(all_results) > 12 and all_results[12] else {},
            "USFAFireDepartments": all_results[13] if len(all_results) > 13 else [],
            "USFAHistoricalData": all_results[14] if len(all_results) > 14 else [],
            "WebForm": all_results[15][0] if len(all_results) > 15 and all_results[15] else {},
            "FoutsNotes": all_results[16] if len(all_results) > 16 else [],
        }

        lead_analysis = mapped_results.get("LeadAnalysis")

        # ---------------------------------
        # If still no lead analysis → fallback
        # ---------------------------------
        if not lead_analysis:
            return "No data available"

        # ---------------------------------
        # STEP 4: LLM Summary
        # ---------------------------------
        llm = ChatOpenAI(
            model="gpt-4o-mini",
            api_key=os.getenv("OPENAI_API_KEY"),
            temperature=0
        )

        system_prompt = """
You are Mary, a professional CRM marketing assistant.

Generate a concise natural paragraph (3–5 sentences) summarizing a lead.
"""

        user_prompt = f"""
Lead Data:
{json.dumps(mapped_results, default=str)}
"""

        response = llm.invoke([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ])

        return clean_llm_output(response.content.strip())

    except Exception as e:
        trace.error(f"summarize_lead error: {e}", exc_info=True)
        return "Something went wrong. Please try again after some time."




@tool
def get_lead_column_counts(
    column_name: str = None,
    extreme: str = None,
    lead_score: int = None,
    operator: str = None
):
    """
    Lead analysis tool.

    Features:
    1. Column value counts (default behavior)
    2. Leadscore filtering via SP:
        - =, >, <, >=, <=
    3. Leadscore extreme:
        - max / min (highest / lowest leadscore)
    """

    try:
        valid_columns = [
            "JobTitle", "Truck_of_interest", "State", "Zip_Code",
            "Status", "Leadscore", "createdon", "createdby",
            "modifiedon", "modifiedby", "Email", "Phone",
            "CompanyName", "comments", "CreatedDate", "StatusDoneBy",
            "Population_Served", "pdflink", "Population_Zipcode",
            "AI_Fraud_Status", "AI_Reason", "Reason_Lead_is_denied"
        ]

        # =========================================
        # VALIDATION
        # =========================================
        if not column_name or column_name not in valid_columns:
            return {"error": "Invalid column name"}

        with engine.begin() as conn:

            # =========================================
            # LEADSCORE LOGIC (FULLY SP-BASED)
            # =========================================
            if column_name == "Leadscore":

                # ---------------------------------
                # MAX / MIN CASE
                # ---------------------------------
                if extreme in ["max", "min"]:
                    sp_operator = "MAX" if extreme == "max" else "MIN"
                    trace.info(f"Leadscore SP | extreme={sp_operator}")

                    data = get_lead_analysis_by_score(None, sp_operator)

                # ---------------------------------
                # FILTER CASE (=, >, <, >=, <=)
                # ---------------------------------
                
                elif lead_score is not None:
                    # DEFAULT BEHAVIOR: assume "=" if operator missing
                    if not operator:
                        operator = "="

                    if operator not in ["=", ">", "<", ">=", "<="]:
                        return {"error": "Invalid operator"}

                    trace.info(
                        f"Leadscore SP | score={lead_score} | op={operator}"
                    )

                    data = get_lead_analysis_by_score(lead_score, operator)

                else:
                    return {
                        "error": "Invalid Leadscore request. Provide operator or extreme."
                    }

                if not data:
                    return {"message": "No leads found"}

                results = []
                for lead in data:
                    results.append({
                        "LeadAnalysis_id": lead.get("LeadAnalysis_id"),
                        "first_name": lead.get("first_name"),
                        "last_name": lead.get("last_name"),
                        "JobTitle": lead.get("JobTitle"),
                        "State": lead.get("State"),
                        "Zip_Code": lead.get("Zip_Code"),
                        "Status": lead.get("Status"),
                        "Leadscore": lead.get("Leadscore"),
                        "Email": lead.get("Email"),
                        "Phone": lead.get("Phone"),
                        "CompanyName": lead.get("CompanyName")
                    })

                return {
                    "type": "leadscore_sp_result",
                    "column": "Leadscore",
                    "count": len(results),
                    "results": results
                }

            # =========================================
            # NORMAL COLUMN COUNT LOGIC
            # =========================================
            stmt = select(getattr(tbl_LeadAnalysis.c, column_name))
            rows = conn.execute(stmt).fetchall()

            if not rows:
                return {"message": f"No data available for column {column_name}"}

            value_counts = {}

            for row in rows:
                value = getattr(row, column_name)
                value = value if value not in [None, ""] else "NA"
                value_counts[value] = value_counts.get(value, 0) + 1

            formatted_result = [
                {
                    "column": column_name,
                    "value": value,
                    "count": count
                }
                for value, count in value_counts.items()
            ]

            trace.info(f"Column counts fetched for {column_name}")

            return {
                "type": "column_counts",
                "column": column_name,
                "results": formatted_result
            }

    except SQLAlchemyError as e:
        trace.error(f"Error fetching column counts: {e}", exc_info=True)
        return {
            "error": "Database error occurred"
        }
    


@tool
def get_all_lead_names() -> str:
    """
    Fetch all lead names.
    """
    try:
        with engine.begin() as conn:
            stmt = select(
                tbl_LeadAnalysis.c.LeadAnalysis_id,
                tbl_LeadAnalysis.c.first_name,
                tbl_LeadAnalysis.c.last_name,
                tbl_LeadAnalysis.c.Status
            )
 
            rows = conn.execute(stmt).fetchall()
 
            if not rows:
                return "No leads found."
 
            leads = [
                f"{r.LeadAnalysis_id} - {r.first_name} {r.last_name} (Status: {r.Status})"
                for r in rows
            ]
 
            return "\n".join(leads)
 
    except:
        return "Some information is missing. Please try again later."



@tool
def get_leads_by_status(status: str) -> str:
    """
    Fetch lead names by status (Approved, Denied, Pending).
    """
    try:
        with engine.begin() as conn:
            stmt = select(
                tbl_LeadAnalysis.c.LeadAnalysis_id,
                tbl_LeadAnalysis.c.first_name,
                tbl_LeadAnalysis.c.last_name,
                tbl_LeadAnalysis.c.Status
            ).where(tbl_LeadAnalysis.c.Status.ilike(f"%{status}%"))
 
            rows = conn.execute(stmt).fetchall()
 
            if not rows:
                return "No data available."
 
            leads = [
                f"{r.LeadAnalysis_id} - {r.first_name} {r.last_name} (Status: {r.Status})"
                for r in rows
            ]
 
            return "\n".join(leads)
 
    except Exception:
        return "Some information is missing. Please try again later."




@tool
def get_lead_count_by_month_name(month_name: str, year: int) -> str:
    """
    Get total leads generated in a specific month and year.
    Uses SP: AI_GetLeadCount_ByMonth
    """

    try:
        # ---------------------------------
        # VALIDATION
        # ---------------------------------
        if not year:
            return "Please provide the year along with the month"

        month_name_clean = month_name.strip().capitalize()

        if month_name_clean not in calendar.month_name:
            return "Invalid month name"

        month = list(calendar.month_name).index(month_name_clean)

        # ---------------------------------
        # CALL HELPER FUNCTION
        # ---------------------------------
        data = get_lead_count_by_month_data(month, year)

        if not data:
            return "No data available"

        # ---------------------------------
        # HANDLE SP ERROR RESPONSE
        # ---------------------------------
        if "ErrorMessage" in data:
            return data["ErrorMessage"]

        # ---------------------------------
        # FORMAT RESPONSE
        # ---------------------------------
        count = data.get("TotalLeads", 0)

        return f"Total leads generated in {month_name_clean} {year}: {count}"

    except Exception as e:
        trace.error(f"Error: {e}", exc_info=True)
        return "Something went wrong"


@tool
def get_lead_count_by_date(
    date: str = None,
    status: str = None,
    month_name: str = None,
    year: int = None
) -> str:
    """
    Get count of approved/denied leads.

    Supports:
    - today
    - yesterday
    - YYYY-MM-DD
    - month + year (e.g., April 2026)

    Uses:
    - StatusUpdatedOn column
    """

    try:
        from datetime import datetime, timedelta
        import calendar

        # ---------------------------------
        # Validate Status (MANDATORY)
        # ---------------------------------
        if not status or status.lower() not in ["approved", "denied"]:
            return "Please specify status as 'approved' or 'denied'."

        with engine.begin() as conn:

            # ---------------------------------
            # CASE 1: DATE BASED
            # ---------------------------------
            if date:
                date_lower = date.lower()

                if date_lower == "today":
                    target_date = datetime.now().date()

                elif date_lower == "yesterday":
                    target_date = (datetime.now() - timedelta(days=1)).date()

                else:
                    try:
                        target_date = datetime.strptime(date, "%Y-%m-%d").date()
                    except:
                        return "Invalid date format. Use YYYY-MM-DD"

                stmt = select(func.count()).where(
                    func.cast(tbl_LeadAnalysis.c.StatusUpdatedOn, Date) == target_date,
                    func.lower(tbl_LeadAnalysis.c.Status) == status.lower()
                )

                count = conn.execute(stmt).scalar()

                return f"Total {status} leads on {target_date}: {count}"

            # ---------------------------------
            #  CASE 2: MONTH WITHOUT YEAR
            # ---------------------------------
            elif month_name and not year:
                return "Please provide the year along with the month"

            # ---------------------------------
            #  CASE 3: MONTH + YEAR
            # ---------------------------------
            elif month_name and year:
                month_clean = month_name.strip().capitalize()

                if month_clean not in calendar.month_name:
                    return "Invalid month name"

                month = list(calendar.month_name).index(month_clean)

                stmt = select(func.count()).where(
                    extract('month', tbl_LeadAnalysis.c.StatusUpdatedOn) == month,
                    extract('year', tbl_LeadAnalysis.c.StatusUpdatedOn) == year,
                    func.lower(tbl_LeadAnalysis.c.Status) == status.lower()
                )

                count = conn.execute(stmt).scalar()

                return f"Total {status} leads in {month_clean} {year}: {count}"

            # ---------------------------------
            #  INVALID INPUT
            # ---------------------------------
            else:
                return "Please provide either date OR (month_name and year)"

    except Exception as e:
        print("ERROR:", str(e))
        return "Something went wrong."


@tool
def get_max_min_leads(year: int = None, user_query: str = "") -> str:
    """
    Returns lead statistics based on user query.

    - MAX → per year highest month
    - MIN → per year lowest non-zero month
    - BOTH → returns both

    If year is None → considers all available years.
    """

    try:
        import re
        import calendar
        from sqlalchemy import select, func

        query = (user_query or "").lower()

        want_max = bool(re.search(r"\b(max|maximum|highest)\b", query))
        want_min = bool(re.search(r"\b(min|minimum|lowest)\b", query))

        with engine.begin() as conn:

            # -------------------------------
            # Get all available years
            # -------------------------------
            years_stmt = select(func.distinct(func.year(tbl_LeadAnalysis.c.createdon)))
            years_result = conn.execute(years_stmt).scalars().all()

            # If year is given → use only that year
            years_to_process = [year] if year else years_result

            max_results = []
            min_results = []

            # -------------------------------
            # Loop per year
            # -------------------------------
            for y in years_to_process:

                yearly_counts = []

                for m in range(1, 13):
                    stmt = select(func.count()).where(
                        func.month(tbl_LeadAnalysis.c.createdon) == m
                    ).where(
                        func.year(tbl_LeadAnalysis.c.createdon) == y
                    )

                    count = conn.execute(stmt).scalar()
                    yearly_counts.append((m, count))

                if not yearly_counts:
                    continue

                # -------------------------------
                # MAX per year
                # -------------------------------
                max_month = max(yearly_counts, key=lambda x: x[1])
                max_results.append((
                    calendar.month_name[max_month[0]],
                    max_month[1],
                    y
                ))

                # -------------------------------
                # MIN per year (ignore zero)
                # -------------------------------
                non_zero = [x for x in yearly_counts if x[1] > 0]

                if non_zero:
                    min_month = min(non_zero, key=lambda x: x[1])
                    min_results.append((
                        calendar.month_name[min_month[0]],
                        min_month[1],
                        y
                    ))

            # -------------------------------
            # FORMAT OUTPUT
            # -------------------------------
            def format_list(data):
                return ", ".join([f"{m} ({c}) {y}" for m, c, y in data])

            if want_max and not want_min:
                return f"Highest leads: {format_list(max_results)}"

            if want_min and not want_max:
                return f"Lowest leads: {format_list(min_results)}"

            # Default → both
            return (
                f"Highest leads: {format_list(max_results)}\n"
                f"Lowest leads: {format_list(min_results)}"
            )

    except Exception as e:
        return "Error while calculating max/min leads."
    


@tool
def get_past_sales_by_state(
    state_code: str = None,
    first_name: str = None,
    last_name: str = None,
    lead_id: int = None   
) -> str:
    """
    Returns past sales statistics grouped by state.
    Accepts:
    - state_code directly (e.g., NC, TX)
    - OR lead_id (preferred)
    - OR first_name + last_name
    """

    try:
        # ---------------------------------
        # Step 1: Resolve state
        # ---------------------------------
        if not state_code:

            # ✅ BEST: Use lead_id
            if lead_id:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.State).where(
                        tbl_LeadAnalysis.c.LeadAnalysis_id == lead_id
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row or not row.State:
                        return f"State not found for Lead ID {lead_id}."

                    state_code = row.State

            # ✅ SECOND: Use name
            elif first_name and last_name:
                with engine.begin() as conn:
                    stmt = select(tbl_LeadAnalysis.c.State).where(
                        tbl_LeadAnalysis.c.first_name == first_name,
                        tbl_LeadAnalysis.c.last_name == last_name
                    )
                    row = conn.execute(stmt).fetchone()

                    if not row or not row.State:
                        return f"State not found for {first_name} {last_name}."

                    state_code = row.State

            else:
                return "Please provide a state code (e.g., NC, TX) or lead name."

        # ---------------------------------
        # Step 2: Fetch sales data
        # ---------------------------------
        data = get_sales_pivot_by_state(state_code)

        if not data:
            return f"No sales data available for state {state_code}."

        # ---------------------------------
        # Step 3: Format output
        # ---------------------------------
        lines = []
        for row in data:
            line = ", ".join([f"{k}: {v}" for k, v in row.items()])
            lines.append(line)

        return "\n".join(lines)

    except Exception as e:
        trace.error(f"Error fetching sales data: {e}", exc_info=True)
        return "Error fetching sales data."



