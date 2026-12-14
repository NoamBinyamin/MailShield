#!/bin/bash
# Runs once, as root, when a new server starts. This is a Terraform
# template: Terraform fills in the placeholders before the server sees
# it, and a doubled dollar sign before a brace means a literal dollar.

# Stop on errors (no "set -x": it would print the database password)
set -euo pipefail

APP_DIR=/opt/mailshield
CW_CONFIG=/opt/aws/amazon-cloudwatch-agent/etc/config.json

# 1. Install required packages
dnf install -y tar python3.11 python3.11-pip amazon-cloudwatch-agent

# 2. Create a non-root application user
useradd --system --no-create-home --shell /sbin/nologin mailshield

install -d -o mailshield -g mailshield \
  /var/log/mailshield /var/cache/mailshield

touch /var/log/mailshield/app.log

# 3. Configure CloudWatch Agent
cat > "$CW_CONFIG" <<'EOF'
{
  "agent": {
    "metrics_collection_interval": 60
  },
  "metrics": {
    "namespace": "CWAgent",
    "append_dimensions": {
      "AutoScalingGroupName": "$${aws:AutoScalingGroupName}",
      "InstanceId": "$${aws:InstanceId}"
    },
    "metrics_collected": {
      "mem": {
        "measurement": ["mem_used_percent"]
      }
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

# 4. Download the application from S3 (using the server's IAM role)
#    and install dependencies
aws s3 cp "s3://${code_bucket}/${code_key}" /tmp/app.tar.gz --region "${region}"
mkdir -p "$APP_DIR"
tar -xzf /tmp/app.tar.gz -C "$APP_DIR"
rm /tmp/app.tar.gz

python3.11 -m venv "$APP_DIR/venv"

"$APP_DIR/venv/bin/pip" install --no-cache-dir \
  -r "$APP_DIR/requirements.txt"

# 5. Retrieve database credentials
DATABASE_URL=$(aws ssm get-parameter \
  --region "${region}" \
  --name "${db_param_name}" \
  --with-decryption \
  --query Parameter.Value \
  --output text)

# Store application settings securely
install -m 600 /dev/null /etc/mailshield.env

cat > /etc/mailshield.env <<EOF
DATABASE_URL=$DATABASE_URL
ENABLE_GMAIL=false
TLDEXTRACT_CACHE=/var/cache/mailshield
EOF

# 6. Configure the application service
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
ExecStart=/opt/mailshield/venv/bin/gunicorn --workers 2 --bind 0.0.0.0:8000 --timeout 30 --no-control-socket app:app
StandardOutput=append:/var/log/mailshield/app.log
StandardError=append:/var/log/mailshield/app.log
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

# Start the application
systemctl daemon-reload
systemctl enable --now mailshield

echo "Setup complete"
