# Zendesk demo

Runs a Chainix chain on every new Zendesk ticket and writes the results back
to the ticket.

## 1. Install

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

While working on the package itself, install your local copy instead:
`pip install -e ../..`

## 2. Configure

Copy `.env.example` to `.env` and fill it in.

To log in to Zendesk, create an OAuth client in Admin Center > Apps and
integrations > APIs > OAuth clients. Set its kind to **Confidential** and
copy the secret when you save it, since it is only shown once. The app gets
and renews access tokens itself. Notes and replies are posted as the admin
who created the client.

Your chain needs these initial variables: `ticket_id`, `ticket_subject`,
`ticket_body` and `customer_email`. Function call steps that act on the ticket
need `ticket_id` as an input. Map each function call step's ID to a function
in `app.py`. The Zendesk helpers are:

| Helper | What the step does |
| --- | --- |
| `zendesk.note_step(text_var)` | Adds the variable's text as an internal note |
| `zendesk.reply_step(text_var, status=None)` | Sends it as a public reply, optionally setting the status |
| `zendesk.tag_step(['tag'])` | Adds tags |
| `zendesk.status_step('solved')` | Sets the status |

## 3. Expose the app to Zendesk

Zendesk needs a public URL. Start the app, then open a tunnel:

```bash
python app.py
cloudflared tunnel --url http://localhost:5050   # or: ngrok http 5050
```

## 4. Set up Zendesk

1. **Webhook:** Admin Center > Apps and integrations > Webhooks > Create
   webhook. Choose "Trigger or automation", set the endpoint to
   `https://<your-tunnel>/zendesk/webhook`, method POST, format JSON.
   Copy its signing secret into `ZENDESK_WEBHOOK_SECRET`.
2. **Trigger:** Admin Center > Objects and rules > Triggers > Add trigger.
   Condition: "Ticket is Created". Action: "Notify active webhook", pick your
   webhook, and use this body:

```json
{
  "ticket_id": "{{ticket.id}}",
  "ticket_subject": "{{ticket.title}}",
  "ticket_body": "{{ticket.description}}",
  "customer_email": "{{ticket.requester.email}}"
}
```

Email your Zendesk support address. A few seconds later the ticket gets a
reply and is solved, or is tagged `needs-human` and left open, plus an
internal note with every decision the chain made and why.
