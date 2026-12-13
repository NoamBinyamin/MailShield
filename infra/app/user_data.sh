#!/bin/bash
# Runs once, as root, when a new app server starts: installs MailShield
# and starts it. Terraform fills in the values written as $${name}
# (in this file, $${...} is how a literal dollar-brace is written).
# The output goes to /var/log/cloud-init-output.log, which the
# CloudWatch agent ships to the setup log group.

# Stop at the first failed command. No "set -x": it would print the
# database URL, which contains the password.
set -euo pipefail

APP_DIR=/opt/mailshield
CW_CONFIG=/opt/aws/amazon-cloudwatch-agent/etc/config.json


echo "== 1. Packages"
dnf install -y git python3.11 python3.11-pip amazon-cloudwatch-agent


echo "== 2. CloudWatch agent (first, so setup errors are visible too)"
cat > "$CW_CONFIG" <<'EOF'
{
  "agent": { "metrics_collection_interval": 60, "run_as_user": "root" },
  "metrics": {
    "namespace": "CWAgent",
    "append_dimensions": {
      "AutoScalingGroupName": "$${aws:AutoScalingGroupName}",
      "InstanceId": "$${aws:InstanceId}"
    },
    "aggregation_dimensions": [["AutoScalingGroupName"]],
    "metrics_collected": {
      "mem":  { "measurement": ["mem_used_percent"] },
      "disk": { "measurement": ["used_percent"], "resources": ["/"] }
    }
  },
  "logs": {
    "logs_collected": {
      "files": {
        "collect_list": [
          {
            "file_path": "/var/log/mailshield/app.log",
            "log_group_name": "${app_log_group}",
            "log_stream_name": "{instance_id}"
          },
          {
            "file_path": "/var/log/cloud-init-output.log",
            "log_group_name": "${setup_log}",
            "log_stream_name": "{instance_id}"
          }
        ]
      }
    }
  }
}
EOF

/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
  -a fetch-config -m ec2 -s -c "file:$CW_CONFIG"


echo "== 3. App code and libraries"
git clone --depth 1 --branch "${repo_branch}" "${repo_url}" "$APP_DIR"
python3.11 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --no-cache-dir -r "$APP_DIR/requirements.txt"


echo "== 4. User that runs the app (not root; it can read the code, not change it)"
useradd --system --no-create-home --shell /sbin/nologin mailshield
install -d -o mailshield -g mailshield /var/log/mailshield /var/cache/mailshield


echo "== 5. Settings: database URL from Parameter Store"
DATABASE_URL=$(aws ssm get-parameter \
  --region "${region}" \
  --name "${db_param_name}" \
  --with-decryption \
  --query Parameter.Value \
  --output text)

# Readable by root only; systemd passes it to the app
install -m 600 /dev/null /etc/mailshield.env
cat > /etc/mailshield.env <<EOF
DATABASE_URL=$DATABASE_URL
ENABLE_GMAIL=false
TLDEXTRACT_CACHE=/var/cache/mailshield
EOF


echo "== 6. Service: gunicorn under systemd (restarted automatically if it crashes)"
cat > /etc/systemd/system/mailshield.service <<'EOF'
[Unit]
Description=MailShield web app
After=network-online.target
Wants=network-online.target

[Service]
User=mailshield
Group=mailshield
WorkingDirectory=/opt/mailshield
EnvironmentFile=/etc/mailshield.env
ExecStart=/opt/mailshield/venv/bin/gunicorn --workers 2 --bind 0.0.0.0:8000 --timeout 30 app:app
StandardOutput=append:/var/log/mailshield/app.log
StandardError=append:/var/log/mailshield/app.log
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

# Keep the log file small on disk (CloudWatch keeps the history)
cat > /etc/logrotate.d/mailshield <<'EOF'
/var/log/mailshield/app.log {
    daily
    rotate 3
    compress
    missingok
    copytruncate
}
EOF

systemctl daemon-reload
systemctl enable --now mailshield

echo "== Setup complete"
