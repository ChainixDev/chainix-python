import os
import random
import threading

from dotenv import load_dotenv
from flask import Flask, abort, request

from chainix import AsyncChainClient
from chainix.zendesk import (
    ZendeskClient,
    format_run_summary,
    parse_webhook,
    verify_webhook,
)

load_dotenv()

# The chain's initial variables. Your Zendesk trigger's JSON body must send
# these keys (see README.md).
CHAIN_VARIABLES = ['ticket_id', 'ticket_subject', 'ticket_body', 'customer_email']

# Log in with an OAuth client if set, otherwise an API token
if os.environ.get('ZENDESK_CLIENT_ID'):
    zendesk = ZendeskClient(
        subdomain=os.environ['ZENDESK_SUBDOMAIN'],
        client_id=os.environ['ZENDESK_CLIENT_ID'],
        client_secret=os.environ['ZENDESK_CLIENT_SECRET'],
    )
else:
    zendesk = ZendeskClient(
        subdomain=os.environ['ZENDESK_SUBDOMAIN'],
        email=os.environ['ZENDESK_EMAIL'],
        api_token=os.environ['ZENDESK_API_TOKEN'],
    )

chainix = AsyncChainClient(
    chain_id=os.environ['CHAINIX_CHAIN_ID'],
    api_key=os.environ['CHAINIX_API_KEY'],
    base_url=os.environ.get('CHAINIX_BASE_URL', 'https://api.chainix.ai'),
)


# Stand-ins for your billing system and CRM. A real app would call Stripe,
# your database, etc. Each receives the step's inputs and returns whether it
# worked plus any variables to update.


def look_up_subscription(inputs):
    # Your business logic here would look up the customer by
    # inputs['customer_email'] and check if they're self-serve or enterprise
    plan_type = random.choice(['self-serve', 'enterprise'])
    return {'success': True, 'vars_to_update': {
        'plan': 'Pro (monthly)',
        'plan_type': plan_type,
        'charge_amount': '$29.00',
        'days_since_charge': '3',
    }}


def cancel_subscription(inputs):
    # Your business logic here would refund the last charge if it was within 14 days
    return {'success': True, 'vars_to_update': {
        'subscription_status': 'cancelled',
        'refund_status': 'refunded',
    }}


def notify_account_rep(inputs):
    print(f"Notified the account rep for {inputs['customer_email']} "
          f"about ticket {inputs['ticket_id']}")
    return {'success': True, 'vars_to_update': {}}


# Map each function call step's ID (copy it from the step in the editor) to
# what it should do.
chainix.register_functions({
    # Look up subscription
    '3894364a-49a1-4e90-a9a9-435747d09ad2': look_up_subscription,
    # Cancel subscription
    'a1608ada-0dfb-4ce2-a52a-22305b6923ce': cancel_subscription,
    # Notify account rep (enterprise customers)
    '00ba95c7-6334-42f5-8ef2-5b15f7a83041': notify_account_rep,
    # Escalate to rep: tag the ticket and leave it open for an agent
    'a970bf7d-65d7-491a-94b4-160a5a6c21ad': zendesk.tag_step(['escalated']),
    # Send reply: post the drafted reply and solve the ticket
    '22d46a56-3ddf-4250-823e-5db0eb48fb41': zendesk.reply_step(
        text_var='reply', status='solved'
    ),
})

app = Flask(__name__)


def handle_ticket(variables):
    try:
        result = chainix.run_chain(variables)
        summary = format_run_summary(result)
    except Exception as e:
        summary = f'Chainix could not process this ticket: {e}'
    ticket_id = variables.get('ticket_id')
    if ticket_id:
        zendesk.add_internal_note(ticket_id, summary)
    else:
        # Without a ticket ID there's no ticket to post the summary on
        print(summary)


@app.post('/zendesk/webhook')
def zendesk_webhook():
    body = request.get_data()

    secret = os.environ.get('ZENDESK_WEBHOOK_SECRET')
    if secret and not verify_webhook(
        body,
        request.headers.get('X-Zendesk-Webhook-Signature'),
        request.headers.get('X-Zendesk-Webhook-Signature-Timestamp'),
        secret,
    ):
        abort(401)

    try:
        variables = parse_webhook(body, CHAIN_VARIABLES)
    except ValueError as e:
        print(f'Rejected webhook: {e}')
        abort(400, str(e))

    # Zendesk doesn't wait for the chain, so answer now and run it after
    threading.Thread(target=handle_ticket, args=(variables,), daemon=True).start()
    return {'received': True}


if __name__ == '__main__':
    app.run(port=int(os.environ.get('PORT', 5050)))
