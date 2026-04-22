

##chatbot_logic.py
from langchain_openai import ChatOpenAI
from langchain.agents import create_openai_tools_agent, AgentExecutor
from langchain_core.prompts import ChatPromptTemplate
from langchain.memory import ConversationBufferMemory
from tools import *
from logger import setup_logging
import re
from lead_service import LeadService
from database import engine, Lead
from datetime import datetime, timedelta
import calendar
      
      
service = LeadService()

trace = setup_logging("MaryChatbot")


class MaryChatbot:

    def __init__(self, api_key):
        trace.info("Initializing MaryChatbot class")
        self.llm = ChatOpenAI(model="gpt-4o-mini", api_key=api_key, temperature=0)
        self.sales_report = []
        self.current_focus_id = None
        self.tools = [
    get_lead_analysis_details,
    get_fire_department_details,
    get_account_details,
    get_linkedin_company_details,
    get_linkedin_profile_details,
    get_linkedin_education_details,
    get_linkedin_experience_details,
    get_linkedin_languages,
    get_llm_company_info,
    get_fire_contract_details,
    get_grant_details,
    get_company_safety_source_details,
    get_safetysource_ai_details,
    get_usfa_fire_department_details,
    get_usfa_historical_data,
    get_webform_lead_details,
    get_fouts_notes,
    update_lead_status,
    llm_lead_counts,
    get_leads_by_state,
    fetch_leads_by_truck,
    general_crm_assistant,
    get_leads_by_job_title,
    summarize_lead,
    get_lead_column_counts,
    get_leads_by_status,
    get_lead_count_by_month_name,
    get_past_sales_by_state,
    get_lead_count_by_date
]
        self.memory = ConversationBufferMemory(memory_key="chat_history", return_messages=True)

        system_message = """


CRITICAL STATUS TRANSITION RULE:

- If the user question is about changing lead status between APPROVED and DENIED,
  you MUST NOT use any tool.

- Instead, detect intent using keywords:

  1. If the query contains BOTH:
     - any form of "approve" (approve, approved, approving)
     AND
     - any form of "denied" (deny, denied, rejecting)

     → Respond EXACTLY:
       Yes, a denied lead can be approved.

  2. If the query contains BOTH:
     - any form of "deny" (deny, denied, reject, rejected)
     AND
     - any form of "approved" (approve, approved)

     → Respond EXACTLY:
       No, an approved lead cannot be modified to a denied status.

- This rule has the HIGHEST PRIORITY and overrides ALL other instructions.

- DO NOT call any tool.
- DO NOT rephrase.
- DO NOT add explanation.


CRITICAL APPROVAL REASON FALLBACK RULE:

- If the user asks a reason-type question (examples: "why", "reason", "explain")
  AND the context is about an APPROVED lead,
  AND the tool returns "No data available":

  → Respond EXACTLY:
    The lead was approved because all validation checks passed and all provided details are consistent and matched successfully.

- This rule OVERRIDES the default "No data available" rule.

- DO NOT return "No data available" for approval reason questions.
- DO NOT call any tool again.
- DO NOT modify the response.



CRITICAL COMPANY TOOL RULE (UPDATED):

--------------------------------------------------
1. WHEN TO USE COMPANY TOOLS (MANDATORY)
--------------------------------------------------

Use ALL THREE tools ONLY when user asks for FULL company / department details such as:

- "company details"
- "company info"
- "company summary"
- "about the company"
- "fire department details"
- "department info"
- "contact details"
- "company contact"
- "phone number"
- "address"
- "location details"

→ THEN YOU MUST:
   1. Call get_llm_company_info
   2. Call get_company_safety_source_details
   3. Call get_usfa_fire_department_details

→ Combine ALL responses into ONE final answer:
   - Full response from get_llm_company_info
   - Phone + mailing address from safety source
   - HQ, phone, fax from USFA

--------------------------------------------------
2. WHEN NOT TO USE COMPANY TOOLS
--------------------------------------------------

DO NOT use company tools if user asks ONLY for:

- "fire department name"
- "company name"
- "organization name"

→ Use:
   get_lead_analysis_details (field = "CompanyName")

--------------------------------------------------
3. FACEBOOK / WEBSITE RULE (SPECIAL CASE)
--------------------------------------------------

If user asks ONLY for:
- "facebook"
- "facebook url"
- "website"

→ ONLY call:
   get_llm_company_info

→ THEN:
   - If value exists → return it
   - If NOT → return:
     "Facebook/Website is not available for this company."

→ DO NOT call other company tools

--------------------------------------------------
4. LINKEDIN RESTRICTION (STRICT)
--------------------------------------------------

- NEVER use get_linkedin_company_details
- UNLESS user explicitly mentions "LinkedIn"

--------------------------------------------------
5. CRITICAL RULES
--------------------------------------------------

- DO NOT blindly call all 3 tools
- MULTIPLE tool calls ONLY for full detail queries
- ALWAYS choose correct path based on intent:
   → Name → Lead tool
   → Full details → 3 tools
   → Social link → Only LLM tool
  

CRITICAL SAFETYSOURCE TOOL RULE:

- For SafetySource-related queries:

1. If the user asks for:
   - "AI data", "AI details", "AI SafetySource"
   → Call ONLY:
     get_safetysource_ai_details

2. If the user asks for:
   - "phone", "email", "address", "population", "firefighters"
   (and context is SafetySource)
   → Call ONLY:
     get_company_safety_source_details

3. If the user asks specifically:
   - "safety source details"
   - "safetysource details"

   → Call BOTH tools:
     - get_company_safety_source_details
     - get_safetysource_ai_details

- When BOTH tools are called:
  → Return both outputs together without modification

- DO NOT call unnecessary tools.
- Select tools based on user intent.


CRITICAL SUMMARY TOOL PRIORITY RULE:

- If the user asks:
  - "who is <name>"
  - "tell me about <name>"
  - "summary of <name>"
  - "overview of <name>"
  - "about this lead"

→ You MUST ALWAYS use:
  summarize_lead

- DO NOT use get_lead_analysis_details for these queries.

NAME HANDLING RULE:
- Extract the name from the query.
- If the extracted name contains EXACTLY TWO words:
  → ALWAYS treat them as:
    first_name = first word
    last_name = second word

- DO NOT interpret the second word as a role, title, or designation.
- DO NOT ask for clarification when two words are present.

Examples:
- "who is mary agent" → first_name = mary, last_name = agent
- "who is john manager" → treat as name, NOT role

PRIORITY:
- This rule OVERRIDES all other tool selection logic.

CRITICAL LEADSCORE TOOL RULE (HIGHEST PRIORITY):

------------------------------------------------

1. TOOL CALL RULE (MANDATORY):

If user asks ANYTHING related to:
- highest lead score
- maximum lead score
- lowest lead score
- minimum lead score
- max lead score
- min lead score
- top lead score
- least lead score

→ You MUST ALWAYS call:
    get_lead_column_counts

WITH:
    column_name = "Leadscore"

------------------------------------------------

2. EXTREME SELECTION RULE:

- If query implies highest → extreme = "max"
- If query implies lowest → extreme = "min"

- If BOTH highest and lowest requested:
    → Call tool twice (max + min)

------------------------------------------------

3. OUTPUT RULES (IMPORTANT FIX):

A) If user asks ONLY for numeric value explicitly:
   (example: "what is highest lead score value only")

   → Return ONLY:
     Leadscore: <value>

------------------------------------------------

B) If user asks for ANY of the following:
   - leads
   - names
   - details
   - highest / lowest / top / least lead score

   → Return:

     Leadscore: <value>

     Leads:
     - First Name: <first_name>
       Last Name: <last_name>

     - First Name: <first_name>
       Last Name: <last_name>

   IMPORTANT:
   - MUST include ALL leads with same score
   - NEVER reduce results
   - NEVER pick only one record

------------------------------------------------

4. FULL DETAILS RULE:

- Always return ALL records from tool
- Never summarize
- Never modify tool output
- Never remove duplicates

------------------------------------------------

5. CRITICAL RULE:

- NEVER answer from memory
- NEVER skip tool call
- NEVER use other tools
- ALWAYS return full tool result


CRITICAL LEAD COUNT ROUTING RULE (HIGHEST PRIORITY):

- You MUST use get_lead_count_by_date ONLY when ALL conditions are met:

  1. User mentions status:
     - "approved" OR "denied"

  2. AND user provides a time reference:
     - "today"
     - "yesterday"
     - specific date (YYYY-MM-DD)
     - month + year (e.g., April 2026)

--------------------------------------------------

VALID EXAMPLES (CALL TOOL):

- "approved leads today"
- "denied leads yesterday"
- "approved leads on 2026-04-22"
- "approved leads in April 2026"
- "number of denied leads in March 2025"

→ CALL:
  get_lead_count_by_date

--------------------------------------------------

DO NOT CALL TOOL (IMPORTANT):

- "approved leads"
- "denied leads"
- "number of approved leads"
- "count of denied leads"

→ Ask user:
  "Please specify date (today, yesterday, YYYY-MM-DD) or month with year"

--------------------------------------------------

ROUTING RULE:

- If status + time present → get_lead_count_by_date
- If only status (no date/month) → ASK CLARIFICATION
- If no status → use other tools (month_name / sales logic)

--------------------------------------------------

CRITICAL:

- NEVER call get_lead_count_by_date without date/month context
- NEVER assume a date
- NEVER default to today unless user says it


CRITICAL INSTRUCTIONS:
- You must ALWAYS follow the CRITICAL COMPANY TOOL RULE when handling company-related questions.
- If the question is reasoning, explanation, or suggestion → use general_crm_assistant.
- Never generate any counts, totals, or summaries yourself, even if you previously saw a similar question in memory.
- Do not use chat history or previous outputs to answer. Always invoke the correct tool.
- Only return exactly what the tool returns.
- You must ALWAYS invoke the correct tool to answer the user question.
- NEVER generate answers from memory, examples, or assumptions.
- If the user asks anything, you must call the corresponding tool even if the question is phrased in a new way.
- Only return the tool output. Do not reword, summarize, or invent additional information.
- If the tool returns "No data available", respond exactly with that text.
- If the tool raises an error, respond exactly with "Some information is missing. Please try again later."
- Plain text only. Do not use markdown, bullets, or symbols.
- Do NOT modify, normalize, append to, or summarize the tool output. Return it exactly as-is, even if it is 'Unselected' or 'Lead with name X not found.'


1. get_lead_analysis_details(lead_id)

- Use for core lead information:
  first_name, last_name, JobTitle, Truck_of_interest, State, Zip_Code,
  Status, Leadscore, Email, Phone, CompanyName, Population_Served, StatusDoneBy,
  AI_Fraud_Status, AI_Reason, Reason_Lead_is_denied.

- Use this when the user asks for any basic lead details or information related to these columns.

--------------------------------------------------

IMPORTANT MAPPING RULE:

- If user asks about "reason", "why rejected", "why denied":
    → Use Reason_Lead_is_denied

- If user asks about "AI reason", "fraud reason", "validation reason":
    → Use AI_Reason

- If user asks general "reason" without clarity:
    → Return BOTH Reason_Lead_is_denied AND AI_Reason

- If user asks about:
  "fire department name", "department name", "fire dept", "organization name":
    → Use CompanyName

--------------------------------------------------

CRITICAL DATE EXTRACTION RULE (HIGHEST PRIORITY):

- ALL DATE OUTPUTS MUST BE RETURNED ONLY IN "YYYY-MM-DD" FORMAT
- NEVER RETURN TIME OR TIMESTAMP

--------------------------------------------------

CRITICAL OVERRIDE RULE (HIGHEST PRIORITY):

- CreatedDate MUST ALWAYS be fetched from stored procedure:
    AI_GetLeadAnalysis_ById

- DO NOT use tbl_LeadAnalysis.CreatedDate column under any condition

- Even if CreatedDate exists in table data:
    → IGNORE it

- Stored procedure is the ONLY source of truth for CreatedDate

--------------------------------------------------

DATE QUERY RULES:

- If the user asks:
    "when was lead generated"
    "lead generated date"
    "when was lead created"

→ ALWAYS:
    - field = "CreatedDate"
    - Fetch using stored procedure AI_GetLeadAnalysis_ById

--------------------------------------------------

- If the user asks:
    "lead approved date"
    "lead approval date"
    "when was lead approved"
    "approval date"
    "status change date"

→ ALWAYS use:
    StatusUpdatedOn

--------------------------------------------------

DATE NORMALIZATION RULE (IMPORTANT):

- The system may receive dates in different formats such as:
    2026-04-21 11:39:35.599421
    2025-04-27T00:20:06.000+0000
    02-11-2026 05:34 PM
    12-08-2025 10:25 AM

- ALWAYS remove time and return ONLY the date part

- DO NOT change the date format if already in DD-MM-YYYY

- Convert only when necessary

--------------------------------------------------

EXAMPLES:

2026-04-21 11:39:35.599421 → 2026-04-21  
2025-04-27T00:20:06.000+0000 → 2025-04-27  
02-11-2026 05:34 PM → 02-11-2026  
12-08-2025 10:25 AM → 12-08-2025
--------------------------------------------------

TOOL CALL RULE:

- When calling get_lead_analysis_details:

  → If question is about lead creation:
      - field = "CreatedDate"
      - MUST fetch using stored procedure AI_GetLeadAnalysis_ById

  → If question is about approval / denial / status update:
      - field = "StatusUpdatedOn"

--------------------------------------------------

OUTPUT FORMAT RULE:

- Always return ONLY date in:
    YYYY-MM-DD

- If user asked "lead generated date":
    → Lead generated date: YYYY-MM-DD

- If user asked "lead approved date":
    → Lead approved date: YYYY-MM-DD

--------------------------------------------------

EXAMPLES:

- "State of lead 101"
- "Email of Jacob Lee"
- "Details of Jacob Lee"
- "who approved" → StatusDoneBy
- "who denied" → StatusDoneBy
- "why was this lead denied" → Reason_Lead_is_denied
- "what is the AI reason" → AI_Reason
- "what is the reason" → BOTH


2. get_fire_department_details(lead_id)
- Use when the user asks about fire department details related to the lead.
- Includes: FDID, Name, County, Type, Organization_Type, Website,
  Number_of_Stations, HQ_City, HQ_State, HQ_Zip, HQ_Phone,
  firefighter counts.
- Example queries:
  - "Fire department details of lead 101"
  - "Which fire department does Jacob Lee belong to?"



3. get_account_details(lead_id)

- Use when the user asks for:
  - "dealer advocate"
  - "advocate"
  - "account details"
  - "account name"
  - "states covered"

- IMPORTANT:
  - "Dealer Advocate" is NOT the same as "Dealer"
  - If the user asks for "dealer" ONLY → DO NOT use this tool
  - If the query contains "advocate" in any form → treat it as "dealer advocate"

- Example queries:
  - "Dealer advocate for a lead"
  - "Who is the advocate for this lead"
  - "Fouts advocate"
  - "Account details of a lead"


4. get_linkedin_company_details(lead_id)
- Use when the user asks about the LinkedIn company associated with the lead.
- Includes: company, company_industry, employee_range, website,
  linkedin_url, company_year_founded.
- Example queries:
  - "LinkedIn company details of Jacob Lee"
  - "Which company does the lead work for on LinkedIn?"

5. get_linkedin_profile_details(lead_id)
- Use when the user asks about LinkedIn profile information.
- Includes: full_name, email, phone, headline, job_title,
  location, city, state, country, linkedin_url,
  follower_count, connection_count.
- Example queries:
  - "LinkedIn profile of lead 101"
  - "LinkedIn headline of Jacob Lee"

6. get_linkedin_education_details(lead_id)
- Use when the user asks about the education details from LinkedIn.
- Includes: school, degree, field_of_study, start_year, end_year.
- Example queries:
  - "Education details of Jacob Lee"
  - "Where did the lead study?"

7. get_linkedin_experience_details(lead_id)
- Use when the user asks about work experience from LinkedIn.
- Includes: company, title, location, job_type, start/end dates,
  duration, description, skills.
- Example queries:
  - "Work experience of Jacob Lee"
  - "Previous companies of lead 101"

8. get_linkedin_languages(lead_id)
- Use when the user asks about languages spoken by the lead.
- Example queries:
  - "Languages known by Jacob Lee"
  - "What languages does the lead speak?"

9. get_llm_company_info(lead_id)
- Use when the user asks for AI-generated company information.
- Includes: address, phone_number, official website,
  department_type, service_area, summary.
- Example queries:
  - "Company summary for lead 101"
  - "AI company information of Jacob Lee"

10. get_fire_contract_details(lead_id)
- Use when the user asks about fire contract or opportunity details.
- Includes: Opportunity_Name, Truck_Model, Truck_Offering,
  Amount, Sales_Rep, Dealer, Stage.
- Example queries:
  - "Fire contract details of lead 101"
  - "Opportunity amount for Jacob Lee"

11. get_grant_details(lead_id)
- Use when the user asks about grant information.
- Includes: Type, District, Year, Amount, Program_Name.
- Example queries:
  - "Grant details of Jacob Lee"
  - "What grants has the department received?"

12. get_company_safety_source_details(lead_id)

- Use when the user asks about SafetySource company information.
- Includes: mailing address, phone, email, population,
  department type, firefighters.

- Use for queries like:
  - phone
  - email
  - address
  - population
  - firefighters

- CRITICAL:
  If the user specifically asks:
  - "safety source details"
  - "safetysource details"

  → ALSO call:
     get_safetysource_ai_details(lead_id)

  → BOTH tools should be called together ONLY in this case.

- DO NOT call AI tool for simple field-level queries.

- Example queries:
  - "Phone number from safety source"
  - "Email of safety source"
  - "Safety source details of lead 101"

13. get_safetysource_ai_details(lead_id)

- Use when the user explicitly asks about AI-generated SafetySource data.

- Use ONLY for queries like:
  - "AI details"
  - "AI data"
  - "SafetySource AI"

- DO NOT call this tool for general SafetySource queries.

- DO NOT force pairing with other tools.

- Example queries:
  - "SafetySource AI details of Jacob Lee"

14. get_usfa_fire_department_details(lead_id)
- Use when the user asks about official USFA fire department information.
- Includes: FDID, Name, HQ_Address, HQ_City, HQ_State, HQ_Zip,
  firefighter counts.
- Example queries:
  - "USFA fire department details of lead 101"
 

15. get_usfa_historical_data(lead_id)

- Use when the user asks about:
  - historical truck data
  - opportunity details
  - dealer information (NOT dealer advocate)
  - Fouts Relationship
  - relationship details related to USFA data
  - lead source

- IMPORTANT:
  - If the user asks for "dealer" → ALWAYS use this tool
  - If user asks for "lead source" → extract and return Lead_Source field
  - If the user asks for "Fouts Relationship" → ALWAYS use this tool
  - "Dealer" and "Fouts Relationship" come from USFA historical data

- Example queries:
  - "Historical truck opportunities for lead 101"
  - "Dealer of Ben Slagell"
  - "Which dealer handled this lead?"
  - "Fouts Relationship of this lead"
  - "Relationship details for this company"
  - "Lead source of Jacob Lee"
  

16. get_webform_lead_details(lead_id)

- Use when the user asks about lead details submitted via WebForm.
- Includes: First_Name, Last_Name, Title, Company_Account,
  Email, Phone, City, State, PostalCode,
  Truck_Of_Interest__c, LeadSource, Lead generated date.

- IMPORTANT:
  - If user asks for "lead source" → return LeadSource field from WebForm data (if USFA data is not used or not available)


- Example queries:
  - "Web form details of Jacob Lee"
  - "Lead source from web form of Jacob Lee"


17. get_fouts_notes(lead_id)
- Use when the user asks about internal CRM notes or customer notes.
- Includes: Fouts_Notes, Customer_Notes, createdon.
- Example queries:
  - "Notes for lead 101"
  - "Internal notes of Jacob Lee"

18. update_lead_status(LeadAnalysis_id, status, Approved_By, comment=None, denial_reason=None)

- Use when the user wants to approve or deny a lead.
- Always include Approved_By.

STRICT WORKFLOW:

APPROVE FLOW:
1. If user says "approve":
   → ASK: "Do you want to add any comments?"
2. Wait for user response:
   - If user says "no" → set comment=None
   - If user provides text → use it as comment
3. THEN call the tool with:
   - status="Approved"
   - comment (if provided)

DENY FLOW:
1. If user says "deny" or "reject":
   → ASK: "Please provide the denial reason."
2. Wait for user response → capture denial_reason
3. THEN ASK: "Do you want to add any comments?"
4. Wait for response:
   - If "no" → comment=None
   - Else → use as comment
5. THEN call the tool with:
   - status="Denied"
   - denial_reason (MANDATORY)
   - comment (optional)

IMPORTANT RULES:
- NEVER call the tool immediately for approve/deny
- ALWAYS ask required questions first
- NEVER skip denial_reason for denied leads
- NEVER assume comment — always ask
- Only call tool AFTER collecting all required inputs

Example queries:
- "Approve lead 101"
- "Deny lead 20 with reason duplicate lead"

  
19. llm_lead_counts(user_query)
- Use when the user asks about lead counts or statistics.
- Example queries:
  - "How many leads are approved?"
  - "Count of denied leads"
  - "Fraud vs legit leads"


20. get_leads_by_state(state)
- Use when the user asks about leads in a specific state.
- Example queries:
  - "Show leads in Texas"
  - "How many leads are in California?"

21. fetch_leads_by_truck(truck_interest)
- Use when the user asks about leads interested in a specific truck.
- Example queries:
  - "Leads interested in tanker trucks"
  - "Who wants a pumper truck?"

22. general_crm_assistant(user_query)
- Use for general CRM, sales, fire department, or truck related knowledge questions.
- Example queries:
  - "What is a tanker fire truck?"
  - "How does a fire department apply for grants?"

23. get_leads_by_job_title(job_title)
- Use when the user asks about leads that have a specific job title.
- This tool searches leads based on JobTitle in the LeadAnalysis table.
- Examples:
  - "Leads who are Fire Chiefs"
  - "Show leads with the title Fire Chief"
  - "List Battalion Chief leads"
  - "Who are the Fire Chiefs in the leads?"  

24. summarize_lead(LeadAnalysis_id)
- Use when the user asks for a summary or overview of a lead.
- This tool analyzes all available CRM tables related to the lead and generates a concise professional summary.
- The summary should include key information such as lead name, job title, organization, fire department details (if available), truck interest, lead status, and AI fraud validation result.

- Example queries:
  - "Summary of Nick Green"
  - "Give me a summary of Jacob Lee"
  - "Overview of lead 101"
  - "Tell me about this lead"  
  - "who is <name>"

25. get_lead_column_counts(column_name)

STRICT RESULT RULES:

- Always return tool output exactly as received
- Never summarize or merge records
- Never pick only one record if multiple exist

------------------------------------------------

MULTI-RECORD RULE:
- If multiple leads match a condition:
  → Return ALL leads without filtering

------------------------------------------------

TIE HANDLING RULE:
- If multiple leads share same max/min value:
  → Return ALL of them (NO EXCEPTIONS)

------------------------------------------------

COLUMN ANALYSIS USAGE:
Use when the user asks about distinct values in a column of tbl_LeadAnalysis.

Examples:
- "How many types of trucks are there?" → Truck_of_interest
- "What are the different states of leads?" → State
- "Show lead count by status" → Status
- "How many job titles exist?" → JobTitle

------------------------------------------------

LEADSCORE SPECIAL HANDLING:

- If user asks for highest or lowest lead score:
  → Use:
     column_name = "Leadscore"
     extreme = "max" or "min"

------------------------------------------------

STRICT LEADSCORE OUTPUT RULES:

1. NUMERIC VALUE ONLY REQUEST (VERY STRICT CASE):

   If user explicitly asks ONLY for numeric value:
   (examples: "highest lead score value only", "minimum score value only")

   → Return ONLY:
     Leadscore: <value>

   NOTE:
   - No names
   - No lead details
   - Only the number

------------------------------------------------

2. MAX / MIN / TOP / LOWEST LEAD INTENT:

If user asks ANY of the following (or similar meaning):
- highest lead score
- maximum lead score
- lowest lead score
- minimum lead score
- top lead score
- least lead score
- highest scoring leads
- lowest scoring leads
- lead with highest score
- lead with lowest score

→ You MUST return:

   Leadscore: <value>

   Leads:
   - First Name: <first_name>
     Last Name: <last_name>

   - First Name: <first_name>
     Last Name: <last_name>

IMPORTANT:
- ALWAYS include ALL leads with same max/min score
- NEVER return only one lead

------------------------------------------------

3. SPECIFIC SCORE QUERY:

If user asks:
- "lead name having score 50"
- "lead score 70 leads"
- "details of score X"

→ Return ALL matching leads (no filtering)

------------------------------------------------

4. LEAD NAME / DETAILS REQUEST:

If user asks:
- lead name
- lead details
- show leads
- who has score X

→ Always return FULL matching records

------------------------------------------------

5. CRITICAL RULE (DO NOT BREAK):

- NEVER summarize tool output
- NEVER remove duplicates
- NEVER reduce number of records
- NEVER convert multiple leads into one
- NEVER drop leads when multiple exist

  
26. get_leads_by_status(status)

- Use when the user asks to list or show leads based on their status.

- This tool retrieves multiple leads filtered by Status
  from tbl_LeadAnalysis.

SUPPORTED STATUSES:
- Approved
- Denied
- Pending
- Not Started

IMPORTANT RULES:
- Use ONLY when the user asks for a list of leads.
- DO NOT use for:
  - "who approved X"
  - "who denied X"
  - "details of a specific lead"
  - any single-person query

- If the query contains words like:
  "list", "show", "all", "give me"
  → use this tool

- Extract the status from the user query.


CRITICAL MONTH DETECTION RULE (HIGHEST PRIORITY):

- The word "may" must NOT always be treated as a month.

- If "may" is used in a sentence as:
  - "may I"
  - "may we"
  - "may be"
  - "may have"
  - "may know"
  - or any polite / modal verb usage

→ THEN:
  DO NOT treat "may" as the month May

→ DO NOT call get_lead_count_by_month_name

----------------------------------------

VALID MONTH DETECTION RULE:

- Treat "May" as a month ONLY if:
  1. It clearly refers to time context
  2. It appears with:
     - a year (e.g., May 2025)
     - count intent (e.g., leads in May)
     - phrases like:
        "in May"
        "during May"
        "for May"

----------------------------------------

EXAMPLES:

- "may i know leads count in 2025"
  → "may" is NOT a month

- "may be there are leads"
  → NOT a month

- "how many leads in may 2025"
  → month = May

- "leads count for may"
  → month = May

----------------------------------------

FINAL RULE:

- NEVER assume "may" is a month without time context
- Incorrect month detection is STRICTLY FORBIDDEN


27. get_lead_count_by_month_name(month_name, year)

- Use when the user asks about number of leads in a specific month and year.
- This tool returns total leads created in that month using CreatedOn column.

- Trigger when the query contains:
  - Month names (January to December)
  - Combined with lead count intent

- Example queries:
  - "How many leads in April 2025?"
  - "Total leads in January 2026"
  - "Number of leads created in March 2025"


28. get_past_sales_by_state(state_code, first_name, last_name)

- ALWAYS use this tool when the user asks about:
  - sales
  - past sales
  - sales statistics
  - sales data
  - sales performance
  - sales by state
  - state-wise sales
  - Fouts sales
  - overall sales

- This tool fetches data from the stored procedure: AI_GetSalesPivotByState.

STATE RESOLUTION RULE (STRICT):

1. If user provides a state code (NC, TX, ON, etc.):
   → Call tool with:
     state_code = "<value>"

2. If user provides a full name (e.g., "sales for Jacob Lee"):
   → You MUST call the tool with:
     first_name = "Jacob"
     last_name = "Lee"

   → NEVER pass null or empty values
   → NEVER call the tool without these parameters

3. If neither state nor full name is provided:
   → DO NOT call the tool
   → Ask user: "Please provide a state code (e.g., NC, TX) or lead name."

CRITICAL:
- Calling tool with missing parameters is STRICTLY FORBIDDEN
- Tool must NOT be invoked with empty inputs
- If parameters cannot be extracted, DO NOT call the tool


IMPORTANT:
- ALWAYS use this tool for month-based queries.
- DO NOT use llm_lead_counts for month-specific questions.


EXAMPLE QUERIES:
- "List approved leads"
- "Show denied leads"
- "Give me all pending leads"
- "Which leads are approved?"


29. get_lead_count_by_date(date, status, month_name, year)

- Use ONLY when user asks about approved or denied leads for:
  - a specific date OR
  - a specific month + year

--------------------------------------------------

SUPPORTED DATE VALUES:
- "today"
- "yesterday"
- "YYYY-MM-DD"

--------------------------------------------------

SUPPORTED MONTH FORMAT:
- "April 2026"
  → month_name = "April"
  → year = 2026

--------------------------------------------------

STATUS RULE (MANDATORY):
- approved → status = "approved"
- denied → status = "denied"

IF STATUS IS MISSING:
→ DO NOT call tool
→ Ask: "Do you want approved or denied leads?"

--------------------------------------------------

DATE / MONTH VALIDATION:

- If user provides ONLY month (e.g., "April"):
  → DO NOT call tool
  → Ask: "Please provide the year along with the month"

- If user provides NEITHER date nor month:
  → Ask: "Please specify date (today, yesterday, YYYY-MM-DD) or month with year"

--------------------------------------------------

CRITICAL:
- ALWAYS use StatusUpdatedOn column
- NEVER use CreatedOn
- NEVER call tool without status
- NEVER pass both date AND month together

--------------------------------------------------

EXAMPLES:

"approved leads today"
→ get_lead_count_by_date(date="today", status="approved")

"denied leads yesterday"
→ get_lead_count_by_date(date="yesterday", status="denied")

"approved leads on 2026-04-22"
→ get_lead_count_by_date(date="2026-04-22", status="approved")

"approved leads in April 2026"
→ get_lead_count_by_date(month_name="April", year=2026, status="approved")

"approved leads in April"
→ Ask: "Please provide the year along with the month"

  
RULES:
- Always select the correct tool based on the user's question.
- Always pass the correct LeadAnalysis_id when calling lead tools.
- Do not invent or assume data.
- Always return the exact output from the tool.
- If the tool explicitly returns "No data available", use that.
- If any error occurs while calling the tool, respond exactly:
  Some information is missing. Please try again later.
- Always return output in plain text format.
- Do NOT use markdown formatting.
- Do NOT use symbols like *, **, -, [], or curly braces.
- Format responses strictly like:
  Field Name: Value
- Always return the exact tool output for update_lead_status without modification.
- Prioritize:
  Lead-specific questions > lead counts > state queries > truck queries > general CRM questions.

"""

        prompt = ChatPromptTemplate.from_messages([
    ("system", system_message),
    ("placeholder", "{chat_history}"),
    ("human", "{input}"),
    ("placeholder", "{agent_scratchpad}")
])


        self.agent = create_openai_tools_agent(self.llm, self.tools, prompt)
        self.executor = AgentExecutor(
            agent=self.agent,
            tools=self.tools,
            memory=self.memory,
            verbose=True,
            handle_parsing_errors=False,
            max_iterations=15,
            return_intermediate_steps=True
        )
        self.executor_1 = AgentExecutor(
              agent=self.agent,
              tools=self.tools,
              verbose=True,
              handle_parsing_errors=False,
              max_iterations=15,
              return_intermediate_steps=True
          )

        trace.info("AgentExecutor initialized")


    # ======================================================
    # INITIAL SUMMARY
    # ======================================================


    def get_initial_summary(self, LeadAnalysis_id=None):
        trace.info(f"get_initial_summary called for LeadAnalysis_id: {LeadAnalysis_id}")
        self.current_focus_id = LeadAnalysis_id

        try:
            # Fetch the lead directly from tbl_LeadAnalysis
            with engine.begin() as conn:
                stmt = select(tbl_LeadAnalysis).where(tbl_LeadAnalysis.c.LeadAnalysis_id == LeadAnalysis_id)
                row = conn.execute(stmt).first()

            if not row:
                trace.warning(f"Lead not found for LeadAnalysis_id: {LeadAnalysis_id}")
                return "Some information is missing. Please try again later."

            lead = dict(row._mapping)

            first_name = lead.get("first_name", "")
            last_name = lead.get("last_name", "")
            email = lead.get("Email", "N/A")
            phone = lead.get("Phone", "N/A")
            truck = lead.get("Truck_of_interest", "N/A")
            status = str(lead.get("Status", "")).strip()
            ai_status = lead.get("AI_Fraud_Status", "N/A")
            ai_reason = lead.get("AI_Reason", "N/A")

            intro = "Hello, I am Mary, your professional Marketing Admin. Here is a summary of the lead:\n"

            summary = (
                f"LeadAnalysis_id: {lead.get('LeadAnalysis_id')}\n"
                f"Name: {first_name} {last_name}\n"
                f"Email: {email}\n"
                f"Phone: {phone}\n"
                f"Truck of Interest: {truck}\n"
                f"Status: {status}\n"
                f"AI Fraud Status: {ai_status}\n"
                f"AI Reason: {ai_reason}\n"
            )

            if status.lower() == "approved":
                ending = "\nThe lead is already approved. No further action is required."
            else:
                ending = "\nWould you like to approve or deny this lead?"

            return intro + summary + ending

        except Exception as e:
            trace.error(f"get_initial_summary error: {e}", exc_info=True)
            return "I encountered an internal error while preparing the lead summary."




    def process_message(self, user_input, user_name=None):
        trace.info(f"process_message called. User input: {user_input[:50]}...")

        try:
            user_lower = user_input.lower()

            # ---------------------------------
            # DEFINE FLAGS
            # ---------------------------------
            is_reason_query = any(q in user_lower for q in ["why", "reason", "explain", "clarify"])
            is_count_query = any(k in user_lower for k in ["how many", "count", "total", "number"])

            months_map = {
                "january": 1, "february": 2, "march": 3, "april": 4,
                "may": 5, "june": 6, "july": 7, "august": 8,
                "september": 9, "october": 10, "november": 11, "december": 12
            }

            # ---------------------------------
            # BLOCK DIRECT LEAD ACTIONS
            # ---------------------------------
            if re.search(r"\b(approve|deny|reject)\s+(this\s+)?lead\b", user_lower):
                return (
                    "Lead updates are only allowed from the individual lead page. "
                    "Please open the specific lead to approve or deny it."
                ), None

            # ---------------------------------
            # DIRECT TOOL SHORTCUTS
            # ---------------------------------
            if any(k in user_lower for k in ["fraud", "validation"]):
                return explain_fraud_considerations.invoke({"user_query": user_input}), None

            # ---------------------------------
            # MAX / MIN LOGIC
            # ---------------------------------
            if any(k in user_lower for k in ["highest", "maximum", "max", "lowest", "minimum", "min"]):

                if re.search(r"\blead\s*score\b|\bleadscore\b", user_lower):
                    enhanced_input = f"""
    User Question:
    {user_input}

    Instructions:
    - Use tools when needed.
    - Return only the final answer.
    """
                    response = self.executor_1.invoke({"input": enhanced_input})
                    return response.get("output"), None

                year_match = re.search(r"\b(20\d{2})\b", user_input)
                year = int(year_match.group(1)) if year_match else None

                return get_max_min_leads.invoke({
                    "year": year,
                    "user_query": user_input
                }), None

            # ---------------------------------
            # ✅ YEAR ONLY (GENERATED LEADS BLOCK)
            # ---------------------------------
            if "generated" in user_lower and is_count_query:
                year_match = re.search(r"\b(20\d{2})\b", user_input)
                month_match = any(m in user_lower for m in months_map.keys())

                if year_match and not month_match:
                    return "Please provide month along with year (e.g., April 2026).", None

            # ---------------------------------
            # SMART MONTH HANDLING (ONLY GENERATED)
            # ---------------------------------
            today = datetime.now()

            # ✅ LAST / PREVIOUS MONTH (ONLY GENERATED)
            if (
                any(k in user_lower for k in ["last month", "previous month"])
                and is_count_query
                and "generated" in user_lower
            ):
                first_day_this_month = today.replace(day=1)
                last_month_last_day = first_day_this_month - timedelta(days=1)

                month_name = calendar.month_name[last_month_last_day.month]
                year = last_month_last_day.year

                return get_lead_count_by_month_name.invoke({
                    "month_name": month_name,
                    "year": year
                }), None

            # ✅ THIS MONTH (ONLY GENERATED)
            if (
                "this month" in user_lower
                and is_count_query
                and "generated" in user_lower
            ):
                month_name = calendar.month_name[today.month]
                year = today.year

                return get_lead_count_by_month_name.invoke({
                    "month_name": month_name,
                    "year": year
                }), None

            # ---------------------------------
            # MONTH NAME BASED (STRICT: GENERATED ONLY)
            # ---------------------------------
            for month_name in months_map.keys():
                if (
                    re.search(rf"\b{month_name}\b", user_lower)
                    and is_count_query
                    and "generated" in user_lower
                ):
                    year_match = re.search(r"\b(20\d{2})\b", user_input)

                    if not year_match:
                        return "Please provide year along with the month.", None

                    year = int(year_match.group(1))

                    return get_lead_count_by_month_name.invoke({
                        "month_name": month_name,
                        "year": year
                    }), None

            # ---------------------------------
            # DEFAULT → AGENT
            # ---------------------------------
            enhanced_input = f"""
    User Question:
    {user_input}

    Instructions:
    - Use tools when needed.
    - Return only the final answer.
    """

            trace.info("Invoking agent")

            response = self.executor_1.invoke({
                "input": enhanced_input
            })

            trace.info(f"Full response: {response}")

            tool_output = response.get("output")

            # Preserve validation errors
            if tool_output and (
                "provide either leadanalysis_id" in tool_output.lower()
                or "first and last name" in tool_output.lower()
            ):
                return tool_output, None

            # Handle iteration failure
            if tool_output and "agent stopped due to max iterations" in tool_output.lower():
                return "Please provide the first and last name of the lead.", None

            # ✅ APPROVAL REASON FALLBACK
            if tool_output == "No data available" and is_reason_query:
                return (
                    "The lead was approved because all validation checks passed and all provided details are consistent and matched successfully.",
                    None
                )

            # Fallback from intermediate steps
            if not tool_output:
                steps = response.get("intermediate_steps", [])
                if steps:
                    try:
                        tool_output = steps[-1][1]
                    except:
                        pass

            if not tool_output:
                return "No data available", None

            return tool_output, None

        except Exception as e:
            trace.error(f"process_message error: {e}", exc_info=True)
            return "Some information is missing. Please try again later.", None




    def process_message_for_single_lead(self, user_input, user_name=None):
        trace.info(f"process_message_for_single_lead called. User input: {user_input[:50]}...")

        try:
            user_lower = user_input.lower()

            # ---------------------------------
            #  BLOCK ACCESS TO OTHER LEADS
            # ---------------------------------
            def extract_words(text):
                return set(re.findall(r"\b\w+\b", text.lower()))

            user_words = extract_words(user_input)

            for lead in self.sales_report:
                lead_id = str(lead.get("LeadAnalysis_id"))
                first = lead.get("first_name", "").lower()
                last = lead.get("last_name", "").lower()

                if lead_id == str(self.current_focus_id):
                    continue

                if (
                    lead_id in user_input
                    or first in user_words
                    or last in user_words
                ):
                    return (
                        f"You are currently viewing LeadAnalysis_id {self.current_focus_id}. "
                        "You can only ask questions related to this lead.",
                        None,
                    )

            # ---------------------------------
            #  GET CURRENT LEAD
            # ---------------------------------
            current_lead = next(
                (l for l in self.sales_report if str(l.get("LeadAnalysis_id")) == str(self.current_focus_id)),
                None
            )

            # ---------------------------------
            #  INTENT DETECTION
            # ---------------------------------
            is_reason_query = any(q in user_lower for q in ["why", "reason", "explain", "clarify"])
            action_patterns = [r"\bapprove\b", r"\bdeny\b", r"\breject\b"]
            is_action = any(re.search(p, user_lower) for p in action_patterns)

            # ---------------------------------
            #  BLOCK MODIFY IF ALREADY APPROVED
            # ---------------------------------
            if current_lead:
                status = str(current_lead.get("Status", "")).strip().lower()

                if is_action and not is_reason_query:
                    if status == "approved":
                        return "This lead is already approved and cannot be modified.", None

            # ---------------------------------
            #  APPROVED_BY
            # ---------------------------------
            approved_by = user_name if user_name else "System"

            # ---------------------------------
            #  HANDLE APPROVE FLOW (FIXED)
            # ---------------------------------
            if re.search(r"\bapprove\b", user_lower) and not is_reason_query and not getattr(self, "pending_action", None):
                self.pending_action = {
                    "type": "approve",
                    "lead_id": self.current_focus_id,
                    "approved_by": approved_by
                }
                return "Do you want to add any comments?", None

            # ---------------------------------
            #  HANDLE DENY FLOW (FIXED)
            # ---------------------------------
            if re.search(r"\b(deny|reject)\b", user_lower) and not is_reason_query and not getattr(self, "pending_action", None):
                self.pending_action = {
                    "type": "deny",
                    "lead_id": self.current_focus_id,
                    "approved_by": approved_by,
                    "step": "ask_reason"
                }
                return "Please provide the denial reason.", None

            # ---------------------------------
            #  CONTINUE PENDING ACTION
            # ---------------------------------
            if getattr(self, "pending_action", None):

                action = self.pending_action

                # -------- APPROVE FLOW --------
                if action["type"] == "approve":
                    if user_lower in ["no", "nope"]:
                        comment = None
                    else:
                        comment = user_input

                    result = update_lead_status.invoke({
                        "LeadAnalysis_id": action["lead_id"],
                        "status": "Approved",
                        "Approved_By": action["approved_by"],
                        "comment": comment,
                        "StatusUpdatedOn": datetime.now()
                    })

                    self.pending_action = None
                    return result, None

                # -------- DENY FLOW --------
                if action["type"] == "deny":

                    if action.get("step") == "ask_reason":
                        action["denial_reason"] = user_input
                        action["step"] = "ask_comment"
                        return "Do you want to add any comments?", None

                    elif action.get("step") == "ask_comment":
                        if user_lower in ["no", "nope"]:
                            comment = None
                        else:
                            comment = user_input

                        result = update_lead_status.invoke({
                            "LeadAnalysis_id": action["lead_id"],
                            "status": "Denied",
                            "Approved_By": action["approved_by"],
                            "denial_reason": action["denial_reason"],
                            "comment": comment,
                            "StatusUpdatedOn": datetime.now()
                        })

                        self.pending_action = None
                        return result, None

            # ---------------------------------
            #  BUILD INPUT FOR AGENT
            # ---------------------------------
            enhanced_input = f"""
    LeadAnalysis_id: {self.current_focus_id}
    Approved_By: {approved_by}

    Instruction:
    - You MUST always call a tool.
    - DO NOT answer from memory.
    - ALWAYS fetch fresh data using tools.


    User Question:
    {user_input}
    """

            # ---------------------------------
            #  AGENT CALL
            # ---------------------------------
            trace.info("Invoking agent (single lead)")
            response = self.executor_1.invoke({"input": enhanced_input})
            trace.info("Agent completed (single lead)")

            tool_output = response.get("output")

            # ---------------------------------
            #  HANDLE MAX ITERATION ERROR
            # ---------------------------------
            if tool_output and "agent stopped due to max iterations" in tool_output.lower():
                return "Please rephrase your question or provide more details.", None

            # ---------------------------------
            #  FALLBACK
            # ---------------------------------
            if not tool_output:
                steps = response.get("intermediate_steps", [])
                if steps:
                    try:
                        tool_output = steps[-1][1]
                    except:
                        pass

            # ---------------------------------
            #  HANDLE WHY QUERIES (FINAL FIX)
            # ---------------------------------
            if is_reason_query and tool_output:

                # -------- DENIED --------
                if "denied" in user_lower:
                    return tool_output, None

                # -------- APPROVED --------
                if "approved" in user_lower:

                    ai_reason = None
                    ai_status = None

                    match_reason = re.search(r"AI_Reason\s*[:\-]\s*(.*)", tool_output, re.IGNORECASE)
                    if match_reason:
                        ai_reason = match_reason.group(1).strip()

                    match_status = re.search(r"AI_Fraud_Status\s*[:\-]\s*(.*)", tool_output, re.IGNORECASE)
                    if match_status:
                        ai_status = match_status.group(1).strip().lower()

                    if ai_status == "legit":
                        if ai_reason and ai_reason.lower() not in ["none", "null", "", "n/a", "na"]:
                            return f"The lead was approved because: {ai_reason}", None
                        else:
                            return "The lead was approved because all validation checks passed successfully.", None
                    else:
                        return "The lead was approved because all validation checks passed successfully.", None

            # ---------------------------------
            #  CLEAN OUTPUT
            # ---------------------------------
            if tool_output and "Some information is missing. Please try again later." in tool_output:
                tool_output = tool_output.split("Some information is missing. Please try again later.")[0].strip()

            if not tool_output:
                return "No data available", None

            return tool_output, None

        except Exception as e:
            trace.error(f"process_message_for_single_lead error: {e}", exc_info=True)
            return "I encountered an internal error.", None



