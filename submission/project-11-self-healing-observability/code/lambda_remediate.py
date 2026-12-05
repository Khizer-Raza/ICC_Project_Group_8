import json
import os
import boto3

ssm = boto3.client("ssm")
ec2 = boto3.client("ec2")
sns = boto3.client("sns")

INSTANCE_ID = os.environ["INSTANCE_ID"]
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")


def lambda_handler(event, context):
    print("Received EventBridge event:", json.dumps(event))

    detail = event.get("detail", {})
    alarm_name = detail.get("alarmName", "unknown-alarm")
    state_value = detail.get("state", {}).get("value", "")
    reason = detail.get("state", {}).get("reason", "")

    if state_value != "ALARM":
        print(f"Ignoring non-ALARM state '{state_value}' for {alarm_name}")
        return {"status": "ignored", "alarm": alarm_name, "state": state_value}

    action_taken = ""

    if alarm_name in ("grp08-alarm-unhealthy-host", "grp08-alarm-high-5xx"):
        resp = ssm.send_command(
            InstanceIds=[INSTANCE_ID],
            DocumentName="AWS-RunShellScript",
            Parameters={
                "commands": [
                    "systemctl restart grp08-app",
                    "systemctl is-active grp08-app",
                ]
            },
            Comment=f"Auto-remediation for {alarm_name}",
        )
        command_id = resp["Command"]["CommandId"]
        action_taken = (
            f"Restarted grp08-app.service on {INSTANCE_ID} via SSM "
            f"(CommandId: {command_id})"
        )
    elif alarm_name == "grp08-alarm-high-cpu":
        ec2.reboot_instances(InstanceIds=[INSTANCE_ID])
        action_taken = f"Rebooted EC2 instance {INSTANCE_ID} due to high CPU"
    else:
        action_taken = f"No remediation mapped for alarm {alarm_name}"

    print(action_taken)

    if SNS_TOPIC_ARN:
        sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=f"[Auto-Remediation] {alarm_name}",
            Message=(
                f"Alarm: {alarm_name}\n"
                f"State: {state_value}\n"
                f"Reason: {reason}\n"
                f"Action Taken: {action_taken}\n"
            ),
        )

    return {"status": "remediated", "alarm": alarm_name, "action": action_taken}
