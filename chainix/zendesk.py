"""
Helpers for running chains on Zendesk tickets.

Receive a ticket from a Zendesk webhook, run a chain on it, and write the
results back to the ticket from function call steps.
"""
import base64
import hashlib
import hmac
import json
import threading
import time
from typing import Any, Callable, Dict, Iterable, Optional, Union

import requests

StepFunction = Callable[[Dict[str, Any]], Dict[str, Any]]
TicketId = Union[int, str]

TICKET_STATUSES = ('new', 'open', 'pending', 'hold', 'solved')

# Scopes requested for client credentials tokens
DEFAULT_SCOPE = 'tickets:read tickets:write'
# Renew client credentials tokens this many seconds before they expire
TOKEN_RENEW_MARGIN = 60


class ZendeskError(Exception):
    """Raised when a Zendesk API request fails."""

    def __init__(self, status_code: int, message: str):
        super().__init__(f"Zendesk API error {status_code}: {message}")
        self.status_code = status_code


def verify_webhook(
    body: Union[bytes, str],
    signature: Optional[str],
    timestamp: Optional[str],
    secret: str,
) -> bool:
    """
    Check that a webhook request really came from Zendesk.

    Zendesk signs each request with the webhook's signing secret. Pass the
    raw request body and the values of the X-Zendesk-Webhook-Signature and
    X-Zendesk-Webhook-Signature-Timestamp headers.

    Returns:
        True if the signature matches, False otherwise
    """
    if not signature or not timestamp:
        return False
    if isinstance(body, bytes):
        body = body.decode('utf-8')
    digest = hmac.new(
        secret.encode('utf-8'),
        (timestamp + body).encode('utf-8'),
        hashlib.sha256,
    ).digest()
    expected = base64.b64encode(digest).decode('utf-8')
    return hmac.compare_digest(expected, signature)


def parse_webhook(
    body: Union[bytes, str, Dict[str, Any]],
    variables: Optional[Iterable[str]] = None,
) -> Dict[str, str]:
    """
    Turn a webhook request body into a chain's initial variables.

    Name the keys in your Zendesk trigger's JSON body after your chain's
    variables, e.g. {"ticket_id": "{{ticket.id}}"}.

    Args:
        body: The raw request body, or the already-parsed JSON
        variables: Only keep these keys. Chains reject variables they don't
            have, so pass your chain's initial variable names here if the
            webhook sends extra fields. Missing keys are left out rather than
            raising: the chain then rejects the run and the reason shows on
            its logs page.

    Returns:
        Dictionary of variable names to string values
    """
    if isinstance(body, (bytes, str)):
        body = json.loads(body)
    if not isinstance(body, dict):
        raise ValueError("Webhook body must be a JSON object.")

    values = {key: '' if value is None else str(value)
              for key, value in body.items()}
    if variables is None:
        return values
    return {name: values[name] for name in variables if name in values}


def format_run_summary(result: Dict[str, Any]) -> str:
    """
    Describe a finished chain run as text, e.g. for an internal note.

    Lists each AI step's answer and explanation, then how the run ended.
    """
    data = result.get('data', {})
    lines = ['Chainix run summary']
    if data.get('log'):
        lines.append('')
    for step in data.get('log', []):
        title = step.get('stepTitle', 'Untitled step')
        res = step.get('res') or {}
        if step.get('stepType') == 'inference':
            answers = ', '.join(
                f"{name}: {value}" for name, value in (res.get('result') or {}).items()
            )
            lines.append(f"- {title}: {answers}")
            if res.get('explanation'):
                lines.append(f"  {res['explanation']}")
        elif step.get('stepType') == 'function_call':
            outcome = 'succeeded' if res.get('success') else 'failed'
            lines.append(f"- {title}: {outcome}")
    lines.append('')
    if data.get('success'):
        lines.append('The run finished successfully.')
    else:
        reason = data.get('errorDiagnosis') or result.get('error') or 'Unknown error'
        lines.append(f"The run stopped: {reason}")
    return '\n'.join(lines)


class ZendeskClient:
    """
    Minimal Zendesk API client.

    Authenticate with one of:
    - client_id and client_secret of a confidential OAuth client (recommended).
      Access tokens are fetched and renewed automatically.
    - oauth_token, an access token you manage yourself.
    - email and api_token. Zendesk is retiring API tokens on April 30, 2027.
    """

    def __init__(
        self,
        subdomain: str,
        *,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        oauth_token: Optional[str] = None,
        email: Optional[str] = None,
        api_token: Optional[str] = None,
        scope: str = DEFAULT_SCOPE,
        timeout: int = 30,
    ):
        """
        Initialize the ZendeskClient.

        Args:
            subdomain: Your Zendesk subdomain, e.g. 'acme' for acme.zendesk.com
            client_id: Identifier of an OAuth client from Admin Center >
                Apps and integrations > APIs > OAuth clients. The client's
                kind must be Confidential.
            client_secret: That OAuth client's secret
            oauth_token: An OAuth access token, instead of client_id and
                client_secret
            email: Email of the Zendesk agent the API token belongs to
            api_token: API token, used together with email
            scope: Space-separated scopes requested with client_id and
                client_secret
            timeout: Seconds to wait for each request
        """
        methods = [
            bool(client_id or client_secret),
            bool(oauth_token),
            bool(email or api_token),
        ]
        if methods.count(True) != 1:
            raise ValueError(
                "Pass one of: client_id and client_secret, oauth_token, or "
                "email and api_token."
            )
        if bool(client_id) != bool(client_secret):
            raise ValueError("Pass both client_id and client_secret.")
        if bool(email) != bool(api_token):
            raise ValueError("Pass both email and api_token.")

        self.base_url = f'https://{subdomain}.zendesk.com/api/v2'
        self.token_url = f'https://{subdomain}.zendesk.com/oauth/tokens'
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers['Content-Type'] = 'application/json'

        self._client_id = client_id
        self._client_secret = client_secret
        self._scope = scope
        self._token_expires_at = 0.0
        self._token_lock = threading.Lock()
        if oauth_token:
            self.session.headers['Authorization'] = f'Bearer {oauth_token}'
        elif email:
            self.session.auth = (f'{email}/token', api_token)

    def _fetch_token(self) -> None:
        """Get a new access token with the client credentials grant."""
        response = requests.post(self.token_url, timeout=self.timeout, data={
            'grant_type': 'client_credentials',
            'client_id': self._client_id,
            'client_secret': self._client_secret,
            'scope': self._scope,
        })
        if not response.ok:
            try:
                data = response.json()
                message = data.get('error_description') or data.get('error')
            except ValueError:
                message = response.text
            raise ZendeskError(response.status_code, str(message))
        data = response.json()
        self.session.headers['Authorization'] = f"Bearer {data['access_token']}"
        # Tokens last 30 minutes by default; expires_in isn't always sent
        lifetime = data.get('expires_in') or 1800
        self._token_expires_at = time.time() + lifetime - TOKEN_RENEW_MARGIN

    def _ensure_token(self, force: bool = False) -> None:
        if not self._client_id:
            return
        with self._token_lock:
            if force or time.time() >= self._token_expires_at:
                self._fetch_token()

    def _request(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        self._ensure_token()
        url = f'{self.base_url}/{path}'
        response = self.session.request(method, url, timeout=self.timeout, **kwargs)
        # A token can be revoked or expire early, so renew it once and retry
        if response.status_code == 401 and self._client_id:
            self._ensure_token(force=True)
            response = self.session.request(
                method, url, timeout=self.timeout, **kwargs
            )
        if not response.ok:
            try:
                message = response.json().get('error', response.text)
            except ValueError:
                message = response.text
            raise ZendeskError(response.status_code, str(message))
        return response.json() if response.content else {}

    # Ticket actions

    def get_ticket(self, ticket_id: TicketId) -> Dict[str, Any]:
        """Fetch a ticket."""
        return self._request('GET', f'tickets/{ticket_id}.json')['ticket']

    def update_ticket(self, ticket_id: TicketId, **fields) -> Dict[str, Any]:
        """Update any ticket fields, e.g. update_ticket(42, priority='high')."""
        return self._request(
            'PUT', f'tickets/{ticket_id}.json', json={'ticket': fields}
        )['ticket']

    def add_internal_note(self, ticket_id: TicketId, body: str) -> Dict[str, Any]:
        """Add a note only agents can see."""
        return self.update_ticket(ticket_id, comment={'body': body, 'public': False})

    def post_reply(
        self,
        ticket_id: TicketId,
        body: str,
        status: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a public reply to the customer, optionally changing the status."""
        fields: Dict[str, Any] = {'comment': {'body': body, 'public': True}}
        if status:
            fields['status'] = _check_status(status)
        return self.update_ticket(ticket_id, **fields)

    def add_tags(self, ticket_id: TicketId, tags: Iterable[str]) -> Dict[str, Any]:
        """Add tags, keeping the ticket's existing ones."""
        return self._request(
            'PUT', f'tickets/{ticket_id}/tags.json', json={'tags': list(tags)}
        )

    def set_status(self, ticket_id: TicketId, status: str) -> Dict[str, Any]:
        """Set the status: new, open, pending, hold or solved."""
        return self.update_ticket(ticket_id, status=_check_status(status))

    # Function call steps
    #
    # Each method returns a function to register with
    # AsyncChainClient.register_function. A function call step only receives
    # its own inputs, so add the ticket ID variable (and any text variable)
    # as inputs to that step in the editor.

    def note_step(self, text_var: str, ticket_var: str = 'ticket_id') -> StepFunction:
        """Step function that adds the text in `text_var` as an internal note."""
        def step(inputs: Dict[str, Any]) -> Dict[str, Any]:
            self.add_internal_note(inputs[ticket_var], inputs[text_var])
            return {'success': True, 'vars_to_update': {}}
        return step

    def reply_step(
        self,
        text_var: Optional[str] = None,
        ticket_var: str = 'ticket_id',
        status: Optional[str] = None,
        text: Optional[str] = None,
    ) -> StepFunction:
        """
        Step function that sends a public reply: the text in `text_var`, or
        fixed `text` such as a canned response.
        """
        if (text_var is None) == (text is None):
            raise ValueError("Pass either text_var or text.")
        if status:
            status = _check_status(status)

        def step(inputs: Dict[str, Any]) -> Dict[str, Any]:
            body = text if text is not None else inputs[text_var]
            self.post_reply(inputs[ticket_var], body, status=status)
            return {'success': True, 'vars_to_update': {}}
        return step

    def tag_step(
        self, tags: Iterable[str], ticket_var: str = 'ticket_id'
    ) -> StepFunction:
        """Step function that adds fixed tags, e.g. ['chainix-refund']."""
        tags = list(tags)

        def step(inputs: Dict[str, Any]) -> Dict[str, Any]:
            self.add_tags(inputs[ticket_var], tags)
            return {'success': True, 'vars_to_update': {}}
        return step

    def status_step(self, status: str, ticket_var: str = 'ticket_id') -> StepFunction:
        """Step function that sets a fixed status, e.g. 'solved'."""
        status = _check_status(status)

        def step(inputs: Dict[str, Any]) -> Dict[str, Any]:
            self.set_status(inputs[ticket_var], status)
            return {'success': True, 'vars_to_update': {}}
        return step


def _check_status(status: str) -> str:
    if status not in TICKET_STATUSES:
        raise ValueError(
            f"Invalid status '{status}'. Use one of: {', '.join(TICKET_STATUSES)}"
        )
    return status
