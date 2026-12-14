"""
AWS Step Functions workflow client abstraction for OrderFlow API handlers.

Requires explicit STATE_MACHINE_ARN configuration and `boto3` when running
without an injected test client. Never pretends local mocks are live AWS.
"""

import json
import os
import re


class WorkflowClientError(Exception):
    """Base error for Step Functions integration."""


class WorkflowConfigurationError(WorkflowClientError):
    """Raised when STATE_MACHINE_ARN or boto3 is unavailable."""


class WorkflowExecutionError(WorkflowClientError):
    """Raised when starting or inspecting a Step Functions execution fails."""

    def __init__(self, message, code=None, is_already_exists=False):
        super().__init__(message)
        self.code = code
        self.is_already_exists = is_already_exists


def build_execution_name(order_id, request_hash):
    """
    Build a deterministic Step Functions execution name (<= 80 chars, [a-zA-Z0-9-_]+).
    """
    sanitized = re.sub(r"[^a-zA-Z0-9-_]", "-", str(order_id)).strip("-")
    if not sanitized:
        sanitized = "order"
    prefix = sanitized[:40]
    suffix = str(request_hash)[:16]
    return f"{prefix}-{suffix}"


class StepFunctionsClient:
    """Production boto3 wrapper around AWS Step Functions StartExecution / DescribeExecution."""

    def __init__(self, state_machine_arn=None, region_name=None, client=None):
        self.state_machine_arn = state_machine_arn or os.environ.get("STATE_MACHINE_ARN")
        if not self.state_machine_arn:
            raise WorkflowConfigurationError(
                "Missing required STATE_MACHINE_ARN environment variable"
            )

        if client is not None:
            self._client = client
        else:
            try:
                import boto3  # pylint: disable=import-outside-toplevel
            except ImportError as exc:
                raise WorkflowConfigurationError(
                    "boto3 is required to invoke AWS Step Functions"
                ) from exc

            kwargs = {}
            resolved_region = region_name or os.environ.get("AWS_REGION")
            if resolved_region:
                kwargs["region_name"] = resolved_region
            self._client = boto3.client("stepfunctions", **kwargs)

    def start_execution(self, order_id, payload, request_hash):
        """Start a Step Functions execution and return {'executionArn', 'startDate'}."""
        exec_name = build_execution_name(order_id, request_hash)
        try:
            resp = self._client.start_execution(
                stateMachineArn=self.state_machine_arn,
                name=exec_name,
                input=json.dumps(payload),
            )
            return {
                "executionArn": resp["executionArn"],
                "startDate": str(resp.get("startDate", "")),
            }
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if code == "ExecutionAlreadyExists":
                raise WorkflowExecutionError(
                    "Workflow execution already exists",
                    code=code,
                    is_already_exists=True,
                ) from exc
            raise WorkflowExecutionError(
                f"Failed to start workflow execution: {code or 'StepFunctionsError'}",
                code=code,
            ) from exc

    def describe_execution(self, execution_arn):
        """Return {'status', 'executionArn'} from Step Functions DescribeExecution."""
        try:
            resp = self._client.describe_execution(executionArn=execution_arn)
            return {
                "executionArn": resp.get("executionArn", execution_arn),
                "status": resp.get("status", "UNKNOWN"),
            }
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            raise WorkflowExecutionError(
                f"Failed to describe workflow execution: {code or 'StepFunctionsError'}",
                code=code,
            ) from exc


def resolve_workflow_client(injected_client=None):
    """Return injected client for testing or construct StepFunctionsClient from env."""
    if injected_client is not None:
        return injected_client
    return StepFunctionsClient()
