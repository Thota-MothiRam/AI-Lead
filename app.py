##app.py
from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from lead_service import LeadService
from chatbot_logic import MaryChatbot
from logger import setup_logging
import os
from dotenv import load_dotenv

load_dotenv()
trace = setup_logging("FlaskServer")

app = Flask(__name__)
CORS(app, resources={
    r"/*": {"origins": "*", "methods": ["GET", "POST", "OPTIONS"], "allow_headers": ["Content-Type", "Authorization"]}
})

service = LeadService()

# ===============================
# CHATBOT INITIALIZATION
# ===============================
try:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY not found")

    trace.info("Initializing MaryChatbot with OpenAI API key")
    chatbot = MaryChatbot(api_key=api_key)
    chatbot.sales_report = service.fetch_and_flatten_leads()
    trace.info(f"Chatbot initialized. Total leads loaded: {len(chatbot.sales_report)}")

except Exception as e:
    trace.error(f"Failed to initialize chatbot: {e}", exc_info=True)


# ===============================
# INITIAL GREETING
# ===============================
@app.route('/api/chatbot-init', methods=['POST'])
def chatbot_init():
    trace.info("Route /api/chatbot-init called")
    data = request.json
    lead_id = data.get("LeadAnalysis_id")
    trace.info(f"LeadAnalysis_id received: {lead_id}")

    # Refresh leads
    chatbot.sales_report = service.fetch_and_flatten_leads()
    trace.info(f"Sales report refreshed. Total leads: {len(chatbot.sales_report)}")

    if lead_id:
        message = chatbot.get_initial_summary(lead_id)
    else:
        message = "Hi! I'm Mary. How can I help you today?"

    trace.info(f"Initial message prepared: {message[:100]}...")
    return jsonify({"response": message})

# ===============================
# SINGLE LEAD CHAT
# ===============================
@app.route('/api/chat', methods=['POST'])
def chat_single_lead():
    trace.info("Route /api/chat called for single lead")
    data = request.json
    user_message = data.get("message", "")
    lead_id = data.get("LeadAnalysis_id")
    user_name = data.get("user_name")
    trace.info(f"User message: {user_message[:50]}..., LeadAnalysis_id: {lead_id}, User: {user_name}")

    chatbot.sales_report = service.fetch_and_flatten_leads()
    trace.info(f"Sales report refreshed. Total leads: {len(chatbot.sales_report)}")

    if not lead_id:
        trace.warning("No LeadAnalysis_id provided in single lead chat")
        return jsonify({"response": "No lead selected. Please provide a LeadAnalysis_id."})

    chatbot.current_focus_id = lead_id
    response_text, _ = chatbot.process_message_for_single_lead(user_input=user_message, user_name=user_name)
    trace.info(f"Response for LeadAnalysis_id {lead_id}: {response_text[:100]}...")

    return jsonify({"response": response_text})

# ===============================
# GENERAL CHAT (ALL LEADS)
# ===============================
@app.route('/chat', methods=['POST'])
def chat_all_leads():
    trace.info("Route /chat called for general chat")
    data = request.json
    user_message = data.get("message", "")
    lead_id = data.get("LeadAnalysis_id")
    user_name = data.get("user_name")
    trace.info(f"User message: {user_message[:50]}..., LeadAnalysis_id: {lead_id}, User: {user_name}")

    try:
        chatbot.sales_report = service.fetch_and_flatten_leads()
        trace.info(f"Sales report refreshed. Total leads: {len(chatbot.sales_report)}")
        if lead_id:
            chatbot.current_focus_id = lead_id
            trace.info(f"Focus set to LeadAnalysis_id {lead_id}")

        response_text, _ = chatbot.process_message(user_input=user_message, user_name=user_name)
        trace.info(f"Response generated: {response_text[:100]}...")
        return jsonify({"response": response_text, "db_updated": False})

    except Exception as e:
        trace.error(f"Chat Error: {str(e)}", exc_info=True)
        return jsonify({"error": "Internal Server Error"}), 500



@app.route('/')
@app.route('/leads-page')
def leads_page():
    return render_template('leads.html')

@app.route('/lead-detail/<lead_id>')
def lead_detail(lead_id):
    leads = service.fetch_and_flatten_leads()
    lead = next((l for l in leads if str(l.get('LeadAnalysis_id')) == str(lead_id)), None)
    if lead:
        return render_template('detail_view.html', lead=lead)
    return "Lead not found", 404

@app.route('/api/leads', methods=['GET'])
def get_all_leads():
    leads = service.fetch_and_flatten_leads()
    return jsonify(leads)


if __name__ == '__main__':
    trace.info("Starting Flask server on 0.0.0.0:5000")
    # app.run(host='0.0.0.0', port=5000, debug=True)
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)






