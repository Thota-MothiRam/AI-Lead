
##database.py
import os
import json
from dotenv import load_dotenv
from datetime import datetime
from sqlalchemy import create_engine, MetaData, Table, Column, Integer, String, Text, DateTime

load_dotenv()

driver = os.getenv("DB_DRIVER").strip()
server = os.getenv("DB_SERVER").strip()
database = os.getenv("DB_NAME").strip()





connection_string = (
    f"mssql+pyodbc://@{server}/{database}"
    f"?driver={driver.replace(' ', '+')}&trusted_connection=yes"
)

engine = create_engine(
    connection_string,
    fast_executemany=True,
    pool_pre_ping=True
)

metadata = MetaData()

Lead = Table(
    "tbl_LeadAnalysis",
    metadata,

    Column("LeadAnalysis_id", Integer, primary_key=True),

    Column("first_name", String(100)),
    Column("last_name", String(100)),

    Column("JobTitle", String(100)),
    Column("Truck_of_interest", String(255)),
    Column("State", String(50)),
    Column("Zip_Code", String(20)),
    Column("Status", String(50)),

    Column("Leadscore", Integer),

    Column("Email", String(255)),
    Column("Phone", String(50)),
    Column("CompanyName", String(255)),

    Column("comments", Text),

    Column("Population_Served", String(100)),
    Column("pdflink", String(500)),

    Column("AI_Fraud_Status", String(50)),
    Column("AI_Reason", String(500)),

    Column("Reason_Lead_is_denied", String(500)),

    Column("StatusDoneBy", Integer),

    Column("modifiedon", DateTime),
    Column("createdon", DateTime),
    Column("CreatedDate", String(100)),
    Column("StatusUpdatedOn", DateTime),
    
)



