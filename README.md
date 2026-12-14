# MailShield

MailShield is a web app that scans an email for phishing indicators and
explains what it found. Upload a `.eml`, `.txt` or `.html` email (or, when
running locally, pick one from a Gmail inbox) and MailShield returns an
overall risk level with the evidence behind it. Every scan is saved to a
history list.

The project has two parts:

1. **The application**: Python and Flask.
2. **The AWS deployment**: Terraform. Two servers behind a load balancer, a
   managed PostgreSQL database and CloudWatch monitoring.

---

## What it checks

| Area | Check | Risk if found |
|---|---|---|
| Links | Link text shows one domain but points to another | High |
| Links | Domain looks like a known brand (e.g. `paypa1.com`) | High |
| Links | Link uses a raw IP address instead of a domain | Medium |
| Links | Link uses plain `http://` | Low |
| Sender | Sender domain looks like a known brand | High |
| Sender | `Reply-To` differs from `From` | Medium |
| Content | Urgent or pressuring wording | Low |
| Attachments | Dangerous file type (e.g. `.exe`, `.js`) | High |

The overall level is the highest level any check found. Checks that could
not run (for example, no headers in an HTML file) are shown as "not
applicable" rather than "safe".

---

## Architecture on AWS

```
                     Internet
                        │ HTTP :80
              ┌─────────▼─────────┐
              │ Application Load  │  health check: GET /health
              │ Balancer (2 AZs)  │
              └────┬─────────┬────┘
                   │ :8000   │ :8000
        ┌──────────▼──┐   ┌──▼──────────┐
        │ EC2 (AZ a)  │   │ EC2 (AZ b)  │   Auto Scaling Group:
        │ gunicorn    │   │ gunicorn    │   always 2 servers,
        └──────┬──────┘   └──────┬──────┘   unhealthy ones replaced
               │ :5432           │
            ┌──▼─────────────────▼──┐
            │ RDS PostgreSQL        │  private subnets, no internet route
            └───────────────────────┘

  Each server, through its IAM role (temporary credentials, no keys):
    S3 bucket        downloads the app code
    Parameter Store  reads the database URL (encrypted)
    CloudWatch       sends logs and memory metrics
```

### AWS services used

| Service | Purpose |
|---|---|
| VPC, subnets, Internet Gateway | Private network over two Availability Zones |
| Security Groups | Firewall: internet → ALB → servers → database only |
| Application Load Balancer | Single public entry point; health checks |
| EC2 + Auto Scaling Group | Two app servers, replaced automatically if unhealthy |
| RDS (PostgreSQL) | Shared scan history for both servers |
| S3 | Private bucket holding the app package |
| Systems Manager Parameter Store | Encrypted database connection URL |
| IAM | Server role with temporary credentials |
| CloudWatch | Metrics, logs, alarms and a dashboard |
| SNS | Email alerts from CloudWatch alarms |
| AWS Budgets | Email alerts on monthly spend |

### Two Terraform layers

| Layer | Folder | Contains | Why separate |
|---|---|---|---|
| Foundation | `infra/foundation` | Network, security groups, database, budget | RDS takes ~10 minutes to create; it is created once and kept |
| App | `infra/app` | Servers, load balancer, S3 code bucket, monitoring | Fast to create and destroy; deployed live |

The app layer reads the foundation's outputs (subnet IDs, security groups,
parameter name) from the foundation's local state file.

---

## Project structure

```
app.py                 Flask web app (routes, logging, health checks)
main.py                Scan pipeline; also a command-line scanner
email_parser.py        Parses .eml / .txt / .html into one data model
analyzers/             URL, sender, content and attachment checks
risk_engine.py         Turns check results into risk levels
history_manager.py     Scan history: SQLite locally, PostgreSQL on AWS
schema.sql             Database table (works in both engines)
logger.py              Structured JSON logs to standard output
gmail_client.py        Optional Gmail integration (local use only)
templates/, static/    Web UI
samples/               Example emails
infra/foundation/      Terraform: network, security groups, RDS, budget
infra/app/             Terraform: servers, ALB, S3, IAM, monitoring
```

---

## Run locally

Requires Python 3.11 or newer.

```
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. History is stored in a local SQLite file
(`history.db`).

Command-line scan of a sample:

```
python main.py samples/example_email.eml
```

**Gmail (optional, local only):** place a Google OAuth client file named
`credentials.json` in the project root. The app requests read-only Gmail
access (`gmail.readonly`) and stores the token in `token.json`. Both files
are in `.gitignore`. Gmail is turned off on AWS (`ENABLE_GMAIL=false`)
because sign-in opens a browser on the machine running the app.

---

## Deploy to AWS

### Prerequisites

- Terraform 1.6+ and the AWS CLI, configured with credentials for the account
- Region: `eu-north-1`

### 1. Foundation (once, before the demo)

```
cd infra/foundation
cp terraform.tfvars.example terraform.tfvars    # set alert_email
terraform init
terraform plan
terraform apply                                 # ~10-15 minutes (RDS)
```

### 2. Package the app

The repository is private, so the servers cannot clone it. Instead,
`git archive` packs the **committed** application files (no `infra/`, no
ignored files such as credentials or state):

```
# from the project root
git archive --format=tar.gz -o infra/app/app.tar.gz HEAD -- . ":(exclude)infra"
tar -tzf infra/app/app.tar.gz                   # review the contents
```

### 3. App layer

```
cd infra/app
cp terraform.tfvars.example terraform.tfvars    # set alert_email
terraform init
terraform plan
terraform apply                                 # ~3-5 minutes
```

Terraform uploads `app.tar.gz` to a private S3 bucket. Each new server runs
`user_data.sh` at startup, which:

1. Installs Python and the CloudWatch agent
2. Downloads and unpacks the app from S3
3. Reads the database URL from Parameter Store
4. Starts the app with gunicorn under systemd, as a non-root user

Then:

- Confirm the SNS subscription email (needed after every app-layer deploy).
- Open the `app_url` output. `/health` checks the app; `/health/db` checks
  the database connection.

### Update the code

1. Commit, then rebuild `app.tar.gz` (step 2) and run `terraform apply`.
2. In the EC2 console, terminate the servers **one at a time**, waiting for
   each replacement to become healthy. The Auto Scaling Group starts new
   servers with the new code; the other server keeps the site up.

### Destroy

```
cd infra/app && terraform destroy               # always first
cd infra/foundation && terraform destroy        # deletes the database and its data
```

Do not stop servers from the EC2 console: the Auto Scaling Group starts
replacements.

---

## Monitoring

| What | Where |
|---|---|
| Healthy servers, request count, HTTP 2xx/3xx/4xx/5xx, CPU, memory | CloudWatch dashboard `mailshield` (`dashboard_url` output) |
| App logs (one JSON line per request or event) | Log group `/mailshield/app`, one stream per server |
| Server setup logs | Log group `/mailshield/setup` |
| Alert: fewer than 2 healthy servers | Alarm `mailshield-unhealthy-hosts` → email |
| Alert: 5 or more server errors (5xx) in 5 minutes | Alarm `mailshield-5xx-errors` → email |
| Alert: spend over 80% of $30, or forecast over $30 | AWS Budgets → email |

---

## Security

- **Network:** only the load balancer is reachable from the internet. Servers
  accept traffic only from the load balancer; the database only from the
  servers, and it has no public address or internet route.
- **No SSH:** no port 22 and no SSH keys. Administrator access goes through
  SSM Session Manager.
- **No stored keys:** servers use an IAM role with temporary credentials.
  The role can read only the single S3 object holding the code.
- **Secrets:** Terraform generates the database password. It is stored
  encrypted in Parameter Store and read at startup, never placed in code or
  in user data. The server keeps it in a file readable only by root.
- **Encryption at rest:** RDS storage, EC2 disks and S3 objects.
- **In transit:** the app connects to RDS over TLS (`sslmode=require`).
- **Instance metadata:** IMDSv2 required.
- **App process:** runs as a dedicated non-root user with no login shell.
- **Repository:** credentials, tokens, Terraform state and `tfvars` files are
  in `.gitignore` and were never committed.

---

## Design decisions and known limitations

This is an MVP: it meets the assignment's requirements and keeps every part
easy to explain. Known trade-offs:

| Decision | Trade-off | Production alternative |
|---|---|---|
| HTTP only | Traffic to the load balancer is not encrypted | HTTPS with a domain and an ACM certificate |
| Single-AZ RDS, 1-day backups | Database is down if its AZ fails | Multi-AZ RDS, longer backup retention |
| Servers in public subnets with public IPs | Avoids a NAT Gateway (~$32/month); security groups still block direct access | Private subnets with a NAT Gateway or VPC endpoints |
| Fixed size of 2 servers | No scaling under load | Scaling policy on CPU or request count |
| Manual code rollout (replace servers) | Requires manual steps | Instance refresh or a CI/CD pipeline |
| AWS managed policy for Session Manager | Also allows reading any Parameter Store value in the account | Custom least-privilege policy |
| Local Terraform state | Single operator; the state file holds the database password | Remote state in encrypted S3 with locking |
| Alerts by email after confirmation | Each app-layer deploy needs a new confirmation | SNS topic in the long-lived layer |

### Approximate cost (eu-north-1)

| State | Per day |
|---|---|
| Everything running | ~$2 |
| Foundation only (RDS) | ~$0.5 |
