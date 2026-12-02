# Chainix

A Python client library for executing chains with chainix.ai

## Installation

```bash
pip install chainix
```

## Quick Start

```python
from chainix import AsyncChainClient

# Initialize the client
client = AsyncChainClient(
    chain_id="your-chains-id-here",
    api_key="your-api-key-here",
)

# Define your custom functions
def refund(inputs):
    try:
        order_id = inputs['order_id']
        print(f"Issuing a refund for order: {order_id}")
    
        # Your business logic here
        # ... process refund ...
        amount = '500'
        
        return {
            'success': True,
            'vars_to_update': {
                'refund_amount': amount
            }
        }
    except Exception as e:
        print(f"Failed to process refund: {e}")
        return {
            'success': False,
            'vars_to_update': {}
        }


def cancel_order(inputs):
    try:
        order_id = inputs['order_id']
        print(f"Cancelling order: {order_id}")
    
        # Your business logic here
        # ... perform cancellation ...
        
        return {
            'success': True,
            'vars_to_update': {}
        }
    except Exception as e:
        print(f"Failed to cancel order: {e}")
        return {
            'success': False,
            'vars_to_update': {}
        }


# Register your functions (use the actual function IDs from the chain on chainix.ai)
client.register_function("your-cancel-function-id", cancel_order)
client.register_function("your-refund-function-id", refund)

# Or, bulk register your functions
functions = {
    "your-cancel-function-id": cancel_order,
    "your-refund-function-id": refund,
}
client.register_functions(functions)

# Execute a chain
# Provide all initial variables needed to start the chain
result = client.run_chain({
    'message_body': 'Hi, please cancel my order',
    'order_id': '33433',
})

print("Chain completed:", result)
```

## Function Requirements

You must register a function corresponding to every function call step in the chain. All registered functions **must** follow these requirements:

### Function Signature
Your functions should accept a single dictionary argument. When the function is called, this dictionary will contain the inputs for that function call step:

```python
def my_function(inputs: dict) -> dict:
    # Your business logic here
    pass
```

**How it works:**
1. You define variables in your chain on chainix.ai (e.g., `order_id`, `user_email`, `action`)
2. You create function call steps in your chain and specify which variables should be passed as inputs to each step
3. When the chain reaches a function call step, it stops and calls your registered function via it's id
4. Your function receives a dictionary where each key is a variable you specified as an input for that step, and each value is the current value of that variable in the chain

**Example:** If you have a function call step with `order_id` and `user_email` as inputs, your function will receive a dictionary that looks like this:
```python
{
    'order_id': '12345',
    'user_email': 'user@example.com'
}
```

### Return Value
Your functions **must** return a dictionary with exactly two keys:

```python
{
    'success': bool,                  # True if function executed successfully, False otherwise
    'vars_to_update': dict[str, Any]  # Variables to update in the chain (can be empty). Each value must match its variable's type
}
```

**Important**: Each function **must** return a dictionary containing these exact two keys. If the return format is incorrect, the chain will fail during client-side execution and won't create any logs to indicate the cause of failure.

**Important**: The keys in `vars_to_update` **must** exactly match the variable names you defined in your chain on chainix.ai. Only variables that exist in your chain can be updated. If you try to update a variable that doesn't exist in your chain, the chain will fail.

### Variable Types

Each variable in your chain has a type, set on chainix.ai. Values you pass to `run_chain` and return in `vars_to_update` **must** match it, or the chain will fail:

| Type | Python value | Example |
| --- | --- | --- |
| string | `str` | `'cancelled'` |
| boolean | `bool` | `True` |
| number | `int` or `float` | `42`, `3.5` |

Values are not converted for you: `'false'` is text, not a boolean, so it fails for a boolean variable. A value of the wrong type ends the run, and `run_chain()` returns the reason under `error`. Your functions receive values with the same types, so a boolean input arrives as `True` or `False`.

A boolean or number variable that no step has set yet is `None`. A string variable that no step has set yet is `''`.

### Example Function Structure

```python
def cancel_order(inputs):
    try:
        # Extract step inputs
        order_id = inputs['order_id']
        customer_upset = inputs['customer_is_upset']

        # Your business logic here
        if customer_upset == 'yes':
            # ... cancellation logic with manager escalation ...
            return {
                'success': True,
                'vars_to_update': {
                    'order_status': 'cancelled',        # Must match variable name in your chain
                    'escalated_to_manager': True        # A boolean variable
                }
            }
        elif customer_upset == 'no':
            # ... cancellation logic without manager escalation ...
            return {
                'success': True,
                'vars_to_update': {
                    'order_status': 'cancelled',        # Must match variable name in your chain
                }
            }
        else:
            return {
                'success': False,
                'vars_to_update': {}
            }
    except Exception as e:
        print(f"Error processing order: {e}")
        return {
            'success': False,
            'vars_to_update': {}
        }
```

## Function Registration

You can register functions individually or in bulk:

```python
# Individual registration
client.register_function("function-id-1", my_function)

# Bulk registration
functions = {
    "function-id-1": cancel_order,
    "function-id-2": refund,
    "function-id-3": process_order,
}
client.register_functions(functions)
```

## Configuration

```python
client = AsyncChainClient(
    chain_id="your-chain-id",           # Your unique chain identifier
    api_key="your-api-key",             # Your API key for authentication
    max_wait_time=300,                  # Max wait time in seconds (optional, default 300)
    poll_interval=5,                    # How often to check status in seconds (optional, default 5, minimum 3)
    verbose=True                        # Whether to print status messages (optional, default True)
)
```

### Silent Mode

For production environments or when you don't want status messages, you can disable verbose output:

```python
client = AsyncChainClient(
    chain_id="your-chain-id",
    api_key="your-api-key",
    verbose=False  # Runs silently
)
```

## Running Chains

### Basic Usage

To run a chain, call `.run_chain()` on the client and provide values for all initial variables. Only provide values for initial variables.

```python
result = client.run_chain(
    initial_variables={
        'message_body': 'Hi, please cancel my order',
        'user_email': 'user@example.com',
        'order_id': '12345',
    }
)
```

### Test Mode

You can run chains in test mode for development and debugging:

```python
result = client.run_chain(
    initial_variables={
        'message_body': 'Hi, please cancel my order',
        'user_email': 'user@example.com',
        'order_id': '12345'
    },
    test=True  # Runs in test mode
)
```

### Run Expiry

When a run reaches a function call step, it pauses until your code runs the function and reports the result back. While `run_chain()` is running, the client does this for you automatically.

> **A run that has no activity for 24 hours expires.** It ends with `errorType: 'expired'`, shows as **Expired** on the chain's logs page, and can't be continued.

A run usually expires because your code stopped before reporting back, for example:

- Your app crashed, restarted or was redeployed in the middle of a run
- `run_chain()` raised a `TimeoutError` after `max_wait_time`. This only stops the client from waiting: the run itself carries on, and if it reaches a function call step it stays paused there until it expires
- The function call step's ID isn't registered, so no function ran

What to know:

- **Reporting back too late fails.** If your code reports back to an expired run, `run_chain()` returns an error result with `errorType: 'expired'` (see [Error Cases](#error-cases)). Start a new run instead.
- **Billing:** a run that expires while waiting on your function is billed like any other run, for the steps that already ran. A run that expires because it got stuck on Chainix's side is never billed.
- **Your functions don't have a 24 hour limit to finish:** the 24 hours is how long a run can go with no activity at all. Keep functions fast regardless, since `run_chain()` waits for them.
- **No need to wait:** you can cancel a waiting run yourself from the chain's logs page at any time.

## Using Any Helpdesk

The Zendesk template in the Chainix app sets up a chain's variables and webhook for you, but chains work with any helpdesk that can send a webhook when a ticket arrives, such as Freshdesk, Intercom, Help Scout or your own app. Connecting one takes four steps:

1. **Create a blank chain** and add an initial variable for each ticket field it needs, such as `ticket_id`, `ticket_subject`, `ticket_body` and `customer_email`.
2. **Run a small server** with the Chainix client that receives the webhook and starts the chain (example below).
3. **In your helpdesk, add a webhook** that runs on new tickets and POSTs JSON to your server. Use your helpdesk's placeholders to fill in the ticket fields, with keys that exactly match your chain's initial variable names.
4. **To act on the ticket**, like replying, tagging or adding a note, add function call steps to the chain and register functions that call your helpdesk's API.

```python
import threading
from flask import Flask, request
from chainix import AsyncChainClient

CHAIN_VARIABLES = ['ticket_id', 'ticket_subject', 'ticket_body', 'customer_email']


def send_reply(inputs):
    # Call your helpdesk's API here, e.g. to post inputs['reply']
    # on ticket inputs['ticket_id']
    return {'success': True, 'vars_to_update': {}}


client = AsyncChainClient(chain_id="your-chain-id", api_key="your-api-key")
client.register_function("your-reply-step-id", send_reply)

app = Flask(__name__)


@app.post('/helpdesk/webhook')
def helpdesk_webhook():
    body = request.get_json()
    variables = {name: str(body.get(name, '')) for name in CHAIN_VARIABLES}
    # Helpdesks don't wait for the chain, so answer now and run it after
    threading.Thread(target=client.run_chain, args=(variables,), daemon=True).start()
    return {'received': True}
```

> **Verify your helpdesk's webhook signature** if it signs its webhooks, so only your helpdesk can start runs with your API key. Your helpdesk's docs explain how.

Using a helpdesk we don't have a template for yet? Let us know at [support@chainix.ai](mailto:support@chainix.ai). It helps us decide which helpdesk to support next.

## Error Handling

The client automatically handles several types of errors:

- **Network errors**: Automatically retries with backoff
- **Function execution errors**: Functions that throw exceptions are treated as failed (`success: False`)
- **Invalid function returns**: If functions don't return the required structure, the chain will stop with a clear error message. Note that if your functions encounter errors but don't throw exceptions (e.g., they fail silently), these errors will not be automatically handled and the chain will fail client-side without creating logs.

### Best Practices

1. **Always wrap the body of your custom function in try-catch blocks**, catch any errors and set success to false in the return dictionary
2. **Return meaningful error information** when functions fail
3. **Validate input arguments** at the start of your functions
4. **Use exact variable names** in `vars_to_update` that match your variables names on the chain configuration on chainix.ai

```python
def robust_function(args):
    try:
        # Validate inputs
        if 'required_field' not in args:
            raise ValueError("Missing required_field")
            
        # Your business logic
        result = perform_business_logic(args)
        
        return {
            'success': True,
            'vars_to_update': {
                'operation_result': result,
                'timestamp': datetime.now().isoformat()
            }
        }
        
    except ValueError as e:
        print(f"Validation error: {e}")
        return {
            'success': False,
            'vars_to_update': {'error_type': 'validation_error'}
        }
    except Exception as e:
        print(f"Unexpected error: {e}")
        return {
            'success': False,
            'vars_to_update': {'error_type': 'unexpected_error'}
        }
```

## Return Values

The `run_chain()` method returns detailed information about the chain execution. **You don't need to handle or use this return value to successfully run chains** - it's provided as an optional feature for debugging, monitoring, or accessing final variable values.

The method returns a dictionary with different structures depending on the outcome:

### Successful Chain Completion

When a chain completes successfully, it returns a dictionary with the following structure:

```python
{
    'complete': True,      # Chain finished running
    'success': True,       # Chain completed without errors
    'data': {
        'runId': 'unique-run-identifier',
        'initialVars': {
            'variable_name_1': 'initial_value1',
            'variable_name_2': 'initial_value2',
            # ... all variables and their starting values
        },
        'vars': {
            'variable_name_1': 'final_value1',
            'variable_name_2': 'final_value2',
            # ... all variables and their final values
        },
        'log': [
            # Array containing details for each step, in execution order
            {
                'stepType': 'inference',
                'stepTitle': 'Analyze Request',
                'updatedVars': {'request_type': 'cancellation'},
                'res': {'result': {'action': 'cancel'}, 'success': True, ...}
            },
            # ... more steps
        ],
        'timestamp': '2024-01-01T12:00:00Z',
        'errorDiagnosis': '',    # Error details (empty string on success)
        'errorType': '',         # Error type (empty string on success)
    }
}
```

**Example successful result:**
```python
result = client.run_chain({
    'message_body': 'Hi, please cancel my order',
    'order_id': '33433',
})

# Result might look like:
{
    'complete': True,
    'success': True,
    'data': {
        'runId': 'run_abc123',
        'initialVars': {
            'message_body': 'Hi, please cancel my order',
            'order_id': '33433'
            'order_status': '',
            'cancellation_date': '',
        },
        'vars': {
            'message_body': 'Hi, please cancel my order',
            'order_id': '33433',
            'order_status': 'cancelled',
            'cancellation_date': '2024-01-01',
        },
        'log': [
            {
                'stepType': 'inference',
                'stepTitle': 'Analyze Message',
                'updatedVars': {'request_type': 'cancellation.'},
                'res': {
                    'result': {'action': 'cancel'},
                    'success': True,
                    'confidence': 1.0,
                    'explanation': 'Customer requested order cancellation'
                }
            },
            {
                'stepType': 'function_call',
                'stepTitle': 'Cancel Order Function',
                'updatedVars': {'order status': 'cancelled', 'cancellation_date': '2024-01-01'},
                'res': {
                    'explanation': 'Order successfully cancelled',
                    'success': True,
                    'updatedVars': {'order status': 'cancelled', 'cancellation_date': '2024-01-01'}
                }
            },
            {
                'stepTitle': 'STOP',
                'stepType': 'endpoint',
                'res': {
                    'explanation': 'Reached "STOP".'
                }
            }
        ],
        'timestamp': '2024-01-01T12:00:00Z',
        'errorDiagnosis': '',
        'errorType': ''
    }
}
```

### Failed Chain Completion

When a chain completes but with errors, it returns:

```python
{
    'complete': True,      # Chain finished running
    'success': False,      # Chain completed with errors
    'data': {
        'runId': 'unique-run-identifier',
        'vars': {
            # Variables and their values when the error occurred
        },
        'log': [
            # Steps that were executed before the error
        ],
        'timestamp': '2024-01-01T12:00:00Z',
        'success': False,
        'errorDiagnosis': 'Description of what went wrong',
        'errorType': 'error_category',
        'initialVars': {
            # Starting variable values
        }
    }
}
```

### Error Cases

When the server rejects a run, for example a missing initial variable, a value of the wrong type, an invalid API key or a chain that doesn't exist, `run_chain` returns the reason instead of raising:

```python
{
    'error': 'Missing initial variable: customer_email.',
    'data': {
        'success': False,
        'errorDiagnosis': 'Missing initial variable: customer_email.',
        'errorType': 'validation_error',
        # ...plus the saved run's details when the server recorded one
    }
}
```

Runs rejected for missing or unknown variables are also saved to the chain's logs page, with the variables that were sent, so you can see what went wrong without access to the caller's logs.

When a chain runs but fails partway, the result has `complete: True` and `success: False`, with details in `errorDiagnosis` and `errorType`.

If your code reports back to a run that already [expired](#run-expiry), the result has the same shape, with `errorType: 'expired'`:

```python
{
    'error': "This run expired after 24 hours with no response from your code, so it can't continue. Start a new run instead.",
    'data': {
        'success': False,
        'errorDiagnosis': "This run expired after 24 hours with no response from your code, so it can't continue. Start a new run instead.",
        'errorType': 'expired'
    }
}
```

`run_chain` raises a `TimeoutError` if the chain doesn't finish within `max_wait_time`, and lets connection errors from `requests` propagate. A timeout only stops the client waiting: the run carries on, and expires if it's left waiting on a function call.

### Server-Side Error Types

When a chain completes with `complete: True` and `success: False`, the `errorType` field will contain one of these specific error categories:

- **`validation_error`**: Invalid input provided (HTTP 400 equivalent)
  - Tried to update a variable that doesn't exist in your chain
  - Missing required initial variables, or variables the chain doesn't have
  - Invalid variable names or values
  - A step's input is larger than its model accepts: about 120,000 tokens, roughly 90,000 words, counting the step's instructions and examples. `errorDiagnosis` names the variable to shorten, and these runs aren't charged
  
- **`function_call_error`**: Your registered function failed during execution
  - Function threw an exception
  - Function returned invalid structure
  - Function returned `success: False`
  
- **`routing_error`**: Chain execution reached a dead end
  - A step's output doesn't point to any next step
  - Invalid routing configuration in the chain
  
- **`circular_error`**: Infinite loop detected
  - The same step was reached twice during execution
  - Prevents chains from running indefinitely
  
- **`low_confidence_error`**: An AI step didn't meet its confidence threshold
  - Too few of a decision step's 5 runs agreed on an answer, or a generate text step returned no value
  - Useful for triggering manual review or alternative workflows

- **`usage_limit_exceeded_error`**: The workspace's plan limits have been reached
  - Free plan: the month's 50 API runs are used up, or a run is too large for the free plan
  - Any plan: the month's tests in the app are used up (runs started from the app only)
  - Any plan: a test run in the app grows larger than one standard $0.25 run. Run it through the API instead, where Team runs are billed by size

- **`expired`**: The run had no activity for 24 hours (see [Run Expiry](#run-expiry))
  - Usually your code stopped before reporting back from a function call step
  - The run can't be continued: start a new one

- **`cancelled`**: Someone cancelled the run from the chain's logs page
  - Only runs that haven't finished can be cancelled
  - The run can't be continued: start a new one

- **`unexpected_error`**: Internal server error (HTTP 500 equivalent)
  - Something went wrong on Chainix's side, not in your chain or your code
  - These runs are never charged
  - Contact support if this occurs frequently

#### Handling Different Error Types

You can implement different logic based on the error type:

```python
result = client.run_chain(initial_variables)

if result.get('complete') and not result.get('success'):
    error_type = result.get('data', {}).get('errorType')
    error_diagnosis = result.get('data', {}).get('errorDiagnosis')
    
    if error_type == 'low_confidence_error':
        # Model wasn't confident - trigger manual review to update context
        print(f"Model uncertain: {error_diagnosis}")
        send_email_to_chain_maintainers(error_diagnosis)
        queue_for_manual_processing(initial_variables)
    else:
        # Handle other error types as needed
        print(f"Chain failed with {error_type}: {error_diagnosis}")
```

### Understanding the Result Structure

**Fields:**

- **`complete`**: Boolean indicating if the chain finished running (regardless of success/failure)
- **`success`**: Boolean indicating if the chain completed without errors
- **`data.vars`**: Dictionary of all variables and their **final values**
- **`data.runId`**: Unique identifier for this specific chain execution
- **`data.log`**: Array showing each step that was executed and its result (see detailed breakdown below)
- **`data.initialVars`**: Dictionary of variables and their **starting values** (useful for comparison)
- **`data.errorDiagnosis`**: Detailed error description (when `success: False`)
- **`data.errorType`**: Category of error that occurred (when `success: False`)

### Understanding the Execution Log

The `data.log` field contains an array of steps in the order they were executed. Each step is a dictionary with these keys:

- **`stepType`**: Type of step executed (`'inference'` for decision and generate text steps, `'function_call'`, `'endpoint'`, or `'variable_checker'`)
- **`stepTitle`**: Name/title of the step
- **`updatedVars`**: Dictionary of variables that were updated (key = variable name, value = new value)
- **`res`**: Result details that vary by step type

#### Step Types and Results

**Decision and Generate Text Steps** (`stepType: 'inference'`):
Both step types in the editor are logged as `'inference'`. A decision step picks one of the answers you defined; it is answered 5 times and `confidence` is the share of runs that agreed. A generate text step writes text and runs once with no confidence check, so `confidenceMethod` is `'none'` and `confidence` is always `1.0`.

```python
{
    'stepType': 'inference',
    'stepTitle': 'Analyze Customer Priority',
    'updatedVars': {'priority_level': 'high'},
    'res': {
        'result': {'priority': 'high'},           # Model's decision outputs
        'success': True,                          # Enough runs agreed
        'threshold': 0.7,                         # Required share of runs
        'confidence': 1.0,                        # Share of runs that agreed
        'confidenceMethod': 'agreement',          # 'none' for generate text steps
        'samples': 5,                             # Times the decision was answered
        'votes': {'high': 5},                     # Answers given across runs
        'explanation': 'I chose "high" because...',  # Model's reasoning
        'updatedVars': {}                         # Variables updated by model
    }
}
```

A generate text step's entry has the same keys, but the value in `result` is the text the model wrote:

```python
'result': {'reply': 'Hi Sam, thanks for reaching out about...'},
```

**Function Call Steps** (`stepType: 'function_call'`):
Executes your registered Python functions.

```python
{
    'stepType': 'function_call',
    'stepTitle': 'Cancel Order Function',
    'updatedVars': {'order_status': 'cancelled'},
    'res': {
        'explanation': 'Function executed successfully',
        'updatedVars': {'order_status': 'cancelled'},  # Variables your function updated
        'success': True                                 # Function execution success
    }
}
```

**Variable Checker Steps** (`stepType: 'variable_checker'`):
Checks and validates variable values.

```python
{
    'stepType': 'variable_checker',
    'stepTitle': 'Check Order ID',
    'updatedVars': {},
    'res': {
        'explanation': 'Successfully checked order_id variable',
        'success': True,                          # Check completed successfully
        'result': {'order_id': '12345'}          # Variable name and its value
    }
}
```

**Endpoint Steps** (`stepType: 'endpoint'`):
Marks chain completion or stopping points.

```python
{
    'stepType': 'endpoint',
    'stepTitle': 'Chain Complete',
    'updatedVars': {},
    'res': {
        'explanation': 'Reached "Chain Complete".'
    }
}
```

### Checking Results

Always check the result structure properly:

```python
import requests

try:
    result = client.run_chain(initial_variables)
except TimeoutError:
    # The client stopped waiting, but the run carries on in Chainix.
    # Check the chain's logs page for how it ends
    print("Chain is taking longer than max_wait_time")
except requests.RequestException as e:
    print(f"Couldn't reach Chainix: {e}")
else:
    data = result.get('data', {})
    if result.get('complete') and result.get('success'):
        print("Chain completed successfully!")
        print(f"Final variables: {data['vars']}")
    else:
        # Covers runs the server rejected (result has an 'error' key) and
        # runs that failed partway (complete is True, success is False)
        print(f"Chain failed: {data.get('errorDiagnosis')} "
              f"(Type: {data.get('errorType')})")
```

### Best Practices for Result Handling

1. **Catch `TimeoutError`**: it means the client stopped waiting, not that the run failed
2. **Check both `complete` and `success` fields** to understand the outcome. Failures still return a result, with the reason in `data.errorDiagnosis` and `data.errorType`
3. **Use `data.vars` for final variable values** - this is the main output
4. **Access nested data safely** using `.get()` method or try/except blocks
5. **Enable verbose mode during development** to see detailed execution logs

```python
def handle_chain_result(result):
    """Safely handle chain execution results"""
    data = result.get('data', {})

    # Failures still return a result: a rejected run has an 'error' key,
    # and a run that failed partway has complete True and success False
    if not (result.get('complete') and result.get('success')):
        error_diagnosis = data.get('errorDiagnosis', 'Unknown error')
        error_type = data.get('errorType', 'Unknown')
        return {
            "error": f"Chain failed: {error_diagnosis}",
            "error_type": error_type
        }

    # Success case
    final_vars = data.get('vars', {})
    run_id = data.get('runId')
    
    return {
        "success": True,
        "variables": final_vars,
        "run_id": run_id
    }

# Usage
result = client.run_chain(initial_variables)
processed_result = handle_chain_result(result)

if processed_result.get("success"):
    print("Variables:", processed_result["variables"])
else:
    print("Error:", processed_result["error"])
```

## License

MIT License