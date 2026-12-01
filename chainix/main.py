import requests
import time
from typing import Any, Callable, Dict, Optional, Tuple

# Chainix ends a run that has had no activity for this long, e.g. one paused
# at a function call step whose code never reported back. Matches the server
RUN_EXPIRY_HOURS = 24


class AsyncChainClient:
    """
    Client for executing asynchronous chains with custom function callbacks.
    """
    
    def __init__(
        self,
        chain_id: str,
        api_key: str,
        base_url: str = "https://api.chainix.ai",
        max_wait_time: int = 300,
        poll_interval: int = 5,
        verbose: bool = True
    ):
        """
        Initialize the AsyncChainClient.
        
        Args:
            chain_id: Unique identifier for your chain
            api_key: API key for authentication
            base_url: Base URL of the chain server
            max_wait_time: Maximum time to wait for chain completion in seconds
            poll_interval: Time between status polls in seconds
            verbose: Whether to print status messages (default True)
        """
        self.chain_id = chain_id
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.max_wait_time = max_wait_time
        self.poll_interval = max(poll_interval, 3)
        self.functions: Dict[str, Callable] = {}
        self.verbose = verbose
        
        # Set up default headers
        self.headers = {
            'X-API-Key': self.api_key,
            'Content-Type': 'application/json'
        }

    def _log(self, message: str):
        """Print message if verbose mode is enabled."""
        if self.verbose:
            print(message)

    
    def register_function(self, function_id: str, function: Callable[[Dict[str, Any]], Any]) -> None:
        """
        Register a function that can be called during chain execution.
        
        Args:
            function_id: Unique identifier for the function
            function: Callable that takes a dictionary of arguments and returns a result
        """
        self.functions[function_id] = function
    
    def register_functions(self, functions: Dict[str, Callable[[Dict[str, Any]], Any]]) -> None:
        """
        Register multiple functions at once.
        
        Args:
            functions: Dictionary mapping function IDs to callable functions
        """
        self.functions.update(functions)
    
    def _error_result(self, response: requests.Response, action: str) -> Dict[str, Any]:
        """
        Log a rejected request and return it shaped like a failed run, so
        callers can read the reason the same way as any other failure.
        """
        try:
            error_data = response.json()
        except ValueError:
            error_data = {}
        message = (
            error_data.get('detail')
            or error_data.get('error')
            or f"HTTP {response.status_code}: {response.text[:200]}"
        )
        self._log(f"{action} failed: {message}")
        data = error_data.get('data') or {}
        data.setdefault('success', False)
        data.setdefault('errorDiagnosis', message)
        # e.g. 'validation_error', or 'expired' when reporting back to a run
        # that expired
        if error_data.get('errorType'):
            data.setdefault('errorType', error_data['errorType'])
        return {'error': message, 'data': data}

    def _call_function(
        self, function_id: str, name: Optional[str], arguments: Dict[str, Any]
    ) -> Tuple[bool, Dict[str, Any], Optional[str]]:
        """
        Run a registered function for a function call step.

        Problems are reported back rather than raised, so the run ends as
        failed with the reason instead of waiting forever.

        Returns:
            (success, vars_to_update, error message or None)
        """
        label = f"'{name}' ({function_id})" if name else f"'{function_id}'"
        if function_id not in self.functions:
            message = (
                f"Function call step {label} isn't registered in your code. "
                f"Register it with register_function('{function_id}', your_function)."
            )
            self._log(message)
            return False, {}, message

        try:
            result = self.functions[function_id](arguments)
        except Exception as e:
            message = f"Function call step {label} raised {type(e).__name__}: {e}"
            self._log(message)
            return False, {}, message

        if (not isinstance(result, dict) or 'success' not in result
                or 'vars_to_update' not in result):
            message = (
                f"Function call step {label} must return a dictionary with "
                f"'success' and 'vars_to_update' keys, got {result!r}."
            )
            self._log(message)
            return False, {}, message
        return result['success'], result['vars_to_update'], None

    def poll_chain_status(self, task_id: str) -> Dict[str, Any]:
        """
        Poll the server for chain status until completion or timeout.
        """
        start_time = time.time()
        status_url = f'{self.base_url}/api/chain-status/{self.chain_id}/{task_id}'

        while time.time() - start_time < self.max_wait_time:
            try:
                status_response = requests.get(status_url, headers=self.headers)

                if not status_response.ok:
                    try:
                        error_data = status_response.json()
                        if error_data.get('detail'):
                            self._log(f"Error polling chain status: {error_data['detail']}")
                        else:
                            self._log(f"Error response: {error_data}")
                    except:
                        self._log(f"Error {status_response.status_code}: {status_response.text}")
                    time.sleep(self.poll_interval)
                    continue

                status_data = status_response.json()
                self._log(f"Async status: {status_data.get('status', 'unknown')}")

                if status_data.get('status') == 'complete':
                    return status_data.get('result', {})
                elif status_data.get('status') == 'failed':
                    # Something broke on Chainix's side: return the reason
                    # like any other failed run instead of raising
                    message = status_data.get('detail') or (
                        "Something went wrong on Chainix's side while "
                        "running this chain."
                    )
                    self._log(f"Chain failed: {message}")
                    return {
                        'error': message,
                        'complete': True,
                        'success': False,
                        'data': {
                            'success': False,
                            'errorDiagnosis': message,
                            'errorType': status_data.get(
                                'errorType', 'unexpected_error'
                            ),
                        },
                    }

                # Chain is still running, wait
                time.sleep(self.poll_interval)
            except requests.RequestException as e:
                self._log(f"Error polling chain status: {e}")
                time.sleep(self.poll_interval)

        raise TimeoutError(
            f"Chain with task id {task_id} did not complete within "
            f"{self.max_wait_time} seconds. The run carries on without this "
            f"client: if it reaches a function call step, it waits there and "
            f"expires after {RUN_EXPIRY_HOURS} hours with no response."
        )

    def run_chain(
        self,
        initial_variables: Dict[str, Any],
        test: bool = False,
    ) -> Dict[str, Any]:
        """
        Execute an asynchronous chain with the provided initial_variables.
        
        Args:
            initial_variables: Dictionary of initial variables for the chain
            test: Whether this is a test run
            vars_to_update: Optional dictionary of variables to update during execution
            
        Returns:
            Dictionary containing the final chain result. If the server
            rejects the run, e.g. for a missing initial variable, it has an
            'error' key with the reason, and data['success'] is False.
        """
        url = f'{self.base_url}/api/run-chain/{self.chain_id}'

        payload = {
            'initial_variables': initial_variables,
            'initial_run': True,
            'test': test,
        }

        vars_to_update = {}

        if vars_to_update:
            payload['vars_to_update'] = vars_to_update

        response = requests.post(url, json=payload, headers=self.headers)
        if not response.ok:
            return self._error_result(response, "Starting the chain")
        
        initial_response = response.json()
        task_id = initial_response.get('data', {}).get('taskId')
        if not task_id:
            raise Exception("No task ID received from initial request.")

        self._log(f"Chain started with task ID: {task_id}")
        response = self.poll_chain_status(task_id)

        while not response.get('complete', False):
            # extract the run ID
            run_id = response.get('run_id')
            # the run is asking for a function call
            func_info = response.get('function')
            if not func_info:
                raise Exception("No function call information found in the response.")

            returned_function_id = func_info.get('id')
            arguments = func_info.get('args')
            success, function_vars_to_update, error_message = self._call_function(
                returned_function_id, func_info.get('name'), arguments
            )

            payload = {
                'run_id': run_id,
                'success': success,
                'initial_run': False,
                'vars_to_update': function_vars_to_update
            }
            # Tell the server why, so the reason shows in the chain's logs
            if error_message:
                payload['error_message'] = error_message

            submit_resp = requests.post(url, json=payload, headers=self.headers)
            if not submit_resp.ok:
                return self._error_result(submit_resp, "Submitting the function result")

            submit_response = submit_resp.json()
            new_task_id = submit_response.get('data', {}).get('taskId')
            if new_task_id:
                self._log(f"Chain continued with task ID: {new_task_id}")
                response = self.poll_chain_status(new_task_id)
            else:
                response = submit_response

        self._log("Chain complete!")
        return response