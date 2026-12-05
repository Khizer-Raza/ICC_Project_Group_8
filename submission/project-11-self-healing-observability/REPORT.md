# Group 08 Final Project Report — Project 11

**Project number and title:** Project 11: Self-Healing Observability and Automated Remediation

## 1. Team

| Member | Roll No. | GitHub username | Section owned |
|---|---|---|---|
| Abubakar Ahmed | 23K-0801 | `abubakar-ahmed-dev` | Project 11: Self-Healing Observability and Automated Remediation |

---

## 2. Executive summary
We built an automated monitoring and self-healing system on AWS (`us-east-1`) so that application failures are detected quickly and fixed without waking an engineer.

- **What we built:** A Python Flask web app running on EC2 behind an Application Load Balancer (ALB), monitored by CloudWatch metrics, dashboards, alarms, and Logs Insights.
- **How it heals:** When a crash makes the app unhealthy, CloudWatch triggers an alarm, notifies the team via SNS email, and runs an EventBridge → Lambda → SSM Run Command workflow that restarts the app automatically.
- **What we proved:** After injecting a fatal crash, AWS detected the outage in **2m 50s**, restarted the service in **3 seconds**, and restored full traffic in **2m 53s** (`173 seconds`).

---

## 3. Architecture
![Architecture](diagrams/architecture.png)
*Figure 1: End-to-end AWS architecture showing traffic flow, CloudWatch observability, SNS alerting, and the EventBridge → Lambda → SSM self-healing loop.*

Our design separates traffic routing, monitoring, and automated recovery into clear layers:

- **Networking (`grp08-vpc`, `10.0.0.0/16`):** Uses two public subnets across `us-east-1a` and `us-east-1b` with an Internet Gateway (`grp08-igw`). Two Availability Zones are required by the ALB, and skipping NAT Gateways kept costs minimal.
- **Security (`grp08-alb-sg`, `grp08-ec2-sg`, `grp08-ec2-role`):** Only the ALB accepts public HTTP traffic on port `80`. The EC2 instance only accepts port `5000` from the ALB security group, and server management uses AWS Systems Manager (SSM) instead of SSH keys.
- **Application & Load Balancing (`grp08-app-ec2`, `grp08-alb`, `grp08-tg`):** Runs a Flask app as a `systemd` service (`grp08-app.service`) with `Restart=no` so crashes stay down until our AWS automation fixes them. The ALB checks `/health` every 10 seconds.
- **Observability (CloudWatch Agent, Dashboard, Alarms, Logs Insights):** Collects ALB metrics, EC2 CPU, memory/disk usage (`CWAgent`), and JSON application logs (`/grp08/app`) to track the Four Golden Signals and find root causes.
- **Alerting & Self-Healing (SNS, EventBridge, Lambda, SSM):** Alarms send emails through `grp08-alerts-topic` and trigger EventBridge → Lambda (`grp08-remediate-fn`), which restarts `grp08-app` via SSM Run Command (or reboots EC2 on high CPU).

---

## 4. Requirements and evidence
- [x] **Application on EC2 behind an Application Load Balancer.** Evidence: [req-01-ec2-behind-alb.png](screenshots/req-01-ec2-behind-alb.png), [alb-dns-visit.png](screenshots/alb-dns-visit.png)
- [x] **CloudWatch dashboard covering the four golden signals (latency, traffic, errors, saturation).** Evidence: [req-02-golden-signals-dashboard.png](screenshots/req-02-golden-signals-dashboard.png)
- [x] **Alarms with SNS notifications, and Logs Insights queries that find a root cause.** Evidence: [alarm-high-5xx-in-alarm-alert.png](screenshots/alarm-high-5xx-in-alarm-alert.png), [alarm-high-5xx-in-alarm-alert-email.png](screenshots/alarm-high-5xx-in-alarm-alert-email.png), [logs-insights-queries-1.png](screenshots/logs-insights-queries-1.png)
- [x] **EventBridge rule and Lambda function that automatically remediates when an alarm fires.** Evidence: [event-bridge-rule-creation-1.png](screenshots/event-bridge-rule-creation-1.png), [lambda-function-creation.png](screenshots/lambda-function-creation.png), [auto-healing-lambda-invocation-logs.png](screenshots/auto-healing-lambda-invocation-logs.png)
- [x] **Injected failure with measured MTTD and MTTR.** Evidence: [auto-healing-shell-script.png](screenshots/auto-healing-shell-script.png), [auto-healing-alarm-history.png](screenshots/auto-healing-alarm-history.png), [auto-healing-email.png](screenshots/auto-healing-email.png)

---

## 5. Implementation steps

### Step 1: Prepare AWS Infrastructure
We set up the core network, firewall rules, and permissions before launching any servers:
- Created `grp08-vpc` (`10.0.0.0/16`) with two public subnets (`us-east-1a`, `us-east-1b`) and enabled auto-assign public IPv4 on both.
- Created `grp08-alb-sg` (port `80` open) and `grp08-ec2-sg` (port `5000` only from `grp08-alb-sg`).
- Created `grp08-ec2-role` with `CloudWatchAgentServerPolicy` and `AmazonSSMManagedInstanceCore`.

![VPC Details](screenshots/vpc-details.png)
*Figure 2: Custom VPC `grp08-vpc` with two public subnets across `us-east-1a` and `us-east-1b` and an Internet Gateway.*

![EC2 IAM Role](screenshots/iam-ec2-role.png)
*Figure 3: IAM role `grp08-ec2-role` allowing the EC2 instance to send CloudWatch metrics/logs and receive SSM commands.*

---

### Step 2: Deploy the Application on EC2
We launched an Amazon Linux 2023 instance (`grp08-app-ec2`) and deployed our Flask app without needing any `.pem` key pair:
- Connected via **SSM Session Manager** in the browser.
- Deployed [app.py](code/app.py) with healthy endpoints (`/health`, `/api/work`) and test failure endpoints (`/fail/error`, `/fail/slow`, `/fail/crash`).
- Configured [grp08-app.service](code/grp08-app.service) with `Restart=no` and structured JSON logging to `/var/log/grp08-app/app.log`.

![EC2 Instance Details](screenshots/ec2-instance-1-details.png)
*Figure 4: Running `grp08-app-ec2` instance with `grp08-ec2-sg` and `grp08-ec2-role` attached.*

![EC2 Setup](screenshots/ec2-setup.png)
*Figure 5: Application deployed and verified locally on EC2 via SSM Session Manager.*

---

### Step 3: Configure the Application Load Balancer
We placed the EC2 instance behind an internet-facing ALB so users only hit a single DNS endpoint:
- Created target group `grp08-tg` listening on port `5000` with `/health` checks every `10s` (healthy/unhealthy threshold = `2`).
- Created `grp08-alb` across both public subnets and verified it returned `200 OK` from the browser.

![Target Group & ALB](screenshots/req-01-ec2-behind-alb.png)
*Figure 6: Target group `grp08-tg` showing `grp08-app-ec2` passing ALB health checks (`Healthy`).*

![ALB DNS Verification](screenshots/alb-dns-visit.png)
*Figure 7: Browser response confirming live traffic is routed through `grp08-alb` to the Flask app.*

---

### Step 4: Configure CloudWatch Monitoring & Four Golden Signals Dashboard
To monitor both application behavior and server health, we installed the CloudWatch Agent and built a central dashboard:
- Configured [amazon-cloudwatch-agent.json](code/amazon-cloudwatch-agent.json) to collect memory/disk usage (`CWAgent`) and stream app logs to `/grp08/app`.
- Created dashboard `grp08-golden-signals` with four widgets: **Latency** (`TargetResponseTime` p50/p95/p99), **Traffic** (`RequestCount`), **Errors** (`HTTPCode_Target_5XX_Count`, `UnHealthyHostCount`), and **Saturation** (`CPUUtilization`, `mem_used_percent`, `disk_used_percent`).

![Four Golden Signals Dashboard](screenshots/req-02-golden-signals-dashboard.png)
*Figure 8: CloudWatch dashboard `grp08-golden-signals` displaying Latency, Traffic, Errors, and Saturation.*

![CloudWatch EC2 Logs](screenshots/cloudwatch-ec2-logs.png)
*Figure 9: Structured JSON application logs streaming from EC2 into the `/grp08/app` CloudWatch log group.*

---

### Step 5 & 6: Configure SNS Notifications & CloudWatch Alarms
We set up fast 1-minute alarms and connected them to email notifications:
- Created SNS topic `grp08-alerts-topic` and confirmed our email subscription.
- Created three 1-minute alarms: `grp08-alarm-unhealthy-host` (`>= 1`), `grp08-alarm-high-5xx` (`>= 5`), and `grp08-alarm-high-cpu` (`> 80%`).
- Tested `grp08-alarm-high-5xx` by hitting `/fail/error` and confirmed the alert email arrived.

![SNS Topic & Subscription](screenshots/sns-topic-and-subscription-creation.png)
*Figure 10: SNS topic `grp08-alerts-topic` with a confirmed email subscription.*

![High 5XX Alarm Triggered](screenshots/alarm-high-5xx-in-alarm-alert.png)
*Figure 11: CloudWatch alarm `grp08-alarm-high-5xx` transitioning into `In alarm` after simulated HTTP 500 errors.*

![SNS Email Alert](screenshots/alarm-high-5xx-in-alarm-alert-email.png)
*Figure 12: AWS Notification email received immediately when the alarm fired.*

---

### Step 7: Root Cause Analysis with CloudWatch Logs Insights
We used [logs-insights-queries.txt](code/logs-insights-queries.txt) on `/grp08/app` to inspect failures without logging into the server:
- **Query 1** filtered `status >= 500` or `ERROR`/`CRITICAL` logs to reveal exact failure messages.
- **Query 2** grouped errors by endpoint and message (`DatabaseConnectionError`).
- **Query 3** identified slow requests (`latency_ms > 500`).

![Logs Insights Root Cause](screenshots/logs-insights-queries-1.png)
*Figure 13: Logs Insights Query 1 isolating HTTP 500 errors and their root-cause `DatabaseConnectionError` message.*

![Logs Insights Error Breakdown](screenshots/logs-insights-queries-2.png)
*Figure 14: Logs Insights Query 2 summarizing total error counts grouped by endpoint and status code.*

![Logs Insights Slow Requests](screenshots/logs-insights-queries-3.png)
*Figure 15: Logs Insights Query 3 identifying slow requests (`latency_ms > 500`) sorted by response time.*

---

### Step 8: Implement Automated Remediation (EventBridge + Lambda + SSM)
We connected CloudWatch alarm events to an automated recovery script:
- Created `grp08-lambda-remediation-role` using [lambda_iam_policy.json](code/lambda_iam_policy.json) so Lambda can run SSM commands, reboot EC2, and publish to SNS.
- Deployed [lambda_remediate.py](code/lambda_remediate.py) as `grp08-remediate-fn`, which restarts `grp08-app` via SSM for unhealthy/5XX alarms and reboots EC2 for high CPU.
- Created EventBridge rule `grp08-alarm-remediation-rule` ([eventbridge_rule_pattern.json](code/eventbridge_rule_pattern.json)) to invoke Lambda whenever any `grp08-alarm-*` enters `ALARM`.

![Lambda Function](screenshots/lambda-function-creation.png)
*Figure 16: Lambda function `grp08-remediate-fn` deployed with `INSTANCE_ID` and `SNS_TOPIC_ARN` environment variables.*

![EventBridge Rule](screenshots/event-bridge-rule-creation-1.png)
*Figure 17: EventBridge rule `grp08-alarm-remediation-rule` matching CloudWatch Alarm state changes to `ALARM`.*

---

### Step 9: Failure Injection & Recovery Testing
We simulated a real application crash using `/fail/crash` and polled `/health` every 5 seconds from PowerShell to measure end-to-end detection and recovery times.

![PowerShell Self-Healing Run](screenshots/auto-healing-shell-script.png)
*Figure 18: PowerShell test log showing failure injection (`T0 = 22:55:19 UTC`), `HTTP 502` downtime, and automatic recovery to `HTTP 200` (`T2 = 22:58:12 UTC`).*

![Alarm History](screenshots/auto-healing-alarm-history.png)
*Figure 19: Alarm history for `grp08-alarm-unhealthy-host` showing `OK -> In alarm` (`22:58:09 UTC`), SNS execution, and auto-reset back to `OK` (`23:01:09 UTC`).*

![Lambda Remediation Logs](screenshots/auto-healing-lambda-invocation-logs.png)
*Figure 20: Lambda CloudWatch Logs confirming `grp08-remediate-fn` restarted `grp08-app.service` via SSM Run Command.*

![Auto-Remediation Email](screenshots/auto-healing-email.png)
*Figure 21: Automated remediation summary email sent by Lambda to the operations team.*

---

## 6. Testing and results

### Test 1: HTTP 5XX Error Spike & Log Analysis
- **How we tested:** Sent 6 requests to `http://<ALB-DNS-NAME>/fail/error`.
- **What happened:** `grp08-alarm-high-5xx` entered `In alarm`, sent an SNS email, and Logs Insights pinpointed `DatabaseConnectionError: timed out connecting to primary DB pool` on `/fail/error`.

### Test 2: Fatal Crash Injection & Self-Healing (MTTD / MTTR)
- **How we tested:** Triggered `/fail/crash`, which terminated the Flask process with exit code `1`. Because `systemd` had `Restart=no`, the service stayed down until AWS remediated it.
- **Measured Results:**

| Milestone | UTC Timestamp | Elapsed from $T_0$ |
|---|---|---|
| **$T_0$ — Failure Injected** (`/fail/crash`, ALB returns `HTTP 502`) | `2026-12-04 22:55:19 UTC` | `0s` |
| **$T_1$ — Detected** (`grp08-alarm-unhealthy-host` enters `In alarm`) | `2026-12-04 22:58:09 UTC` | **`170s` (`2m 50s`)** |
| **$T_2$ — Recovered** (Lambda SSM restart + ALB returns `HTTP 200`) | `2026-12-04 22:58:12 UTC` | **`173s` (`2m 53s`)** |
| **Alarm Cleared** (`In alarm -> OK`) | `2026-12-04 23:01:09 UTC` | `350s` (`5m 50s`) |

- **MTTD (Time to Detect = $T_1 - T_0$):** **2m 50s (170s)** — caused by two 10s ALB health check failures (~20s) plus CloudWatch's 1-minute metric aggregation and evaluation window.
- **Remediation Time ($T_2 - T_1$):** **3 seconds** — EventBridge triggered Lambda, and SSM restarted `grp08-app` almost instantly.
- **MTTR (Time to Recover = $T_2 - T_0$):** **2m 53s (173s)**.

---

## 7. Defend It
**Question:** Which kinds of failure should never be auto-remediated, and why?

**Our answer:**
Auto-remediation is only safe for stateless, repeatable, and reversible issues (like restarting a crashed web worker). The following failures should **never** be auto-remediated without human review:

- **Database corruption or stateful storage failures:** Automatically restarting, failing over, or resyncing a primary database can overwrite valid records, cause split-brain conflicts, or lead to permanent data loss.
- **Security breaches or suspected attacks:** If an alarm fires due to unauthorized access or unusual traffic, automatically restarting or terminating the instance wipes out forensic evidence (memory, active connections, local state) and lets the attacker exploit the same hole again.
- **Cascading failures and bad deployments:** If a broken code release causes a crash loop across multiple services, blind auto-remediation (like restarting every server or scaling out) creates a retry storm that makes the outage worse.
- **Destructive or irreversible changes:** Actions like deleting EBS volumes, terminating stateful servers, or editing IAM/firewall rules carry too much risk if triggered by a false-positive metric.

---

## 8. What went wrong
- **The problem:** During our first crash test, `grp08-alarm-unhealthy-host` entered `In alarm` (`UnHealthyHostCount = 1`), but `grp08-remediate-fn` never ran and the app stayed down.
- **How we diagnosed it:** We traced the pipeline step by step: the ALB target was `Unhealthy`, the CloudWatch alarm was `In alarm`, and Lambda had zero logs. That pointed directly to **EventBridge**. Checking EventBridge (`us-east-1` → `default` bus → `Rules`) showed that `grp08-alarm-remediation-rule` was missing because it had not been saved properly in `us-east-1`.
- **How we fixed it:** We recreated `grp08-alarm-remediation-rule` in `us-east-1` with `grp08-remediate-fn` as the target, manually started `grp08-app` once so the alarm returned to `OK` (EventBridge only fires on state changes), and re-ran the test — achieving full recovery in 3 seconds after detection.

---

## 9. Cost
- **Estimated monthly cost (24/7):** ~\$20–\$28/month (ALB ~\$16.20 + `t2/t3.micro` ~\$7.50–\$8.50 + CloudWatch metrics/logs ~\$1–\$3).
- **Actual cost incurred:** **< \$0.50** (all resources ran only for a few hours under Free Tier limits and stayed well below our \$1.00 AWS Budget alert).
- **Cost-saving improvement without hurting reliability:** Use an ARM Graviton **`t4g.micro`** instance instead of `t2/t3.micro` (lower hourly cost with better performance) and keep CloudWatch log retention at 7 days.

---

## 10. Cleanup
All `grp08-*` resources (EventBridge rule, Lambda function, CloudWatch alarms/dashboard/log groups, SNS topic, ALB, target group, EC2 instance, VPC/subnets/IGW/security groups, and IAM roles) were deleted after testing.

- Cleanup evidence: *(Add `screenshots/cleanup-...png` once saved)*

---

## 11. Lessons learned
In a real production environment, we would improve this setup by:
- **Running across multiple instances:** Use an Auto Scaling Group with at least 2 EC2 instances across 2 AZs so one crash causes zero downtime while remediation runs.
- **Using private subnets:** Place EC2 instances in private subnets rather than public subnets for stronger network isolation.
- **Adding a cooldown / circuit breaker:** Track remediation attempts (e.g., in DynamoDB) so Lambda stops restarting a broken app after 2–3 failed tries and escalates to an engineer.
- **Using Infrastructure as Code (IaC):** Define the entire stack in Terraform or CloudFormation so deployments and cleanups are repeatable and error-free.

---

## 12. Individual contributions

| Member | What they built | Key commits or pull requests |
|---|---|---|
| `abubakar-ahmed-dev` | Built the full Project 11 AWS stack (`grp08-*`), Flask app & systemd service, CloudWatch Agent & Four Golden Signals dashboard, Alarms & SNS, Logs Insights queries, EventBridge + Lambda SSM remediation, MTTD/MTTR failure testing, diagram, and report. | Branch `project-11-self-healing` |
