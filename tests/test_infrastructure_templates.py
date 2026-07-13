import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class InfrastructureTemplateTests(unittest.TestCase):
    def test_sam_template_has_reliable_runtime_resources(self):
        text = (ROOT / "template.yaml").read_text(encoding="utf-8")

        for required in (
            "Transform: AWS::Serverless-2016-10-31",
            "Type: AWS::Serverless::Function",
            "Type: AWS::Scheduler::Schedule",
            "ScheduleExpressionTimezone: Asia/Shanghai",
            "ScheduleExpression: cron(30 12 * * ? *)",
            "ScheduleExpression: cron(0 17 * * ? *)",
            "ScheduleExpression: cron(30 21 * * ? *)",
            "ScheduleExpression: cron(59 23 * * ? *)",
            '<aws.scheduler.scheduled-time>',
            '"trigger":"primary"',
            '"trigger":"followup"',
            '"trigger":"evening"',
            '"trigger":"final"',
            "DeadLetterConfig:",
            'Mode: "OFF"',
            "Type: AWS::SQS::Queue",
            "Type: AWS::DynamoDB::Table",
            "VisibilityTimeout: 900",
            "maxReceiveCount: 5",
            "BatchSize: 1",
            "ScalingConfig:",
            "MaximumConcurrency: 2",
            "Timeout: 120",
            "MemorySize: 256",
            "Runtime: python3.12",
            "DcaStartDate:",
            "DcaDailyAmount:",
            "DCA_START_DATE: !Ref DcaStartDate",
            "DCA_DAILY_AMOUNT: !Ref DcaDailyAmount",
        ):
            self.assertIn(required, text)

        self.assertNotIn("ReservedConcurrentExecutions:", text)
        self.assertNotIn("cron(35 12 * * ? *)", text)
        self.assertNotIn('"trigger":"watchdog"', text)
        self.assertEqual(text.count('<aws.scheduler.scheduled-time>'), 4)

    def test_sam_template_has_retention_alerting_and_expected_outputs(self):
        text = (ROOT / "template.yaml").read_text(encoding="utf-8")

        for required in (
            "MessageRetentionPeriod: 345600",
            "MessageRetentionPeriod: 1209600",
            "RetentionInDays: 14",
            "TimeToLiveSpecification:",
            "AttributeName: expires_at",
            "Type: AWS::CloudWatch::Alarm",
            "ApproximateNumberOfMessagesVisible",
            "Type: AWS::SNS::Topic",
            "Protocol: email",
            "ReportQueueUrl:",
            "ReportQueueArn:",
            "DeadLetterQueueUrl:",
            "StateTableName:",
            "AlertTopicArn:",
        ):
            self.assertIn(required, text)

    def test_sam_template_keeps_runtime_permissions_scoped(self):
        text = (ROOT / "template.yaml").read_text(encoding="utf-8")

        self.assertIn("parameter/okx-btc-report/prod/*", text)
        self.assertIn("Action: ssm:GetParameters", text)
        self.assertIn("- dynamodb:GetItem", text)
        self.assertIn("- dynamodb:UpdateItem", text)
        self.assertIn("- sqs:ReceiveMessage", text)
        self.assertIn("Action: sqs:SendMessage", text)
        self.assertNotIn("Action: '*'", text)
        self.assertNotIn("Resource: '*'", text)
        self.assertNotIn("VpcConfig:", text)

    def test_bootstrap_trust_is_parameterized_and_scoped_to_one_branch(self):
        text = (ROOT / "infra" / "bootstrap.yaml").read_text(encoding="utf-8")

        for required in (
            "GitHubOwner:",
            "GitHubRepository:",
            "GitHubBranch:",
            "https://token.actions.githubusercontent.com",
            "token.actions.githubusercontent.com:aud",
            "sts.amazonaws.com",
            '"token.actions.githubusercontent.com:sub": !Sub '
            '"repo:${GitHubOwner}/${GitHubRepository}:ref:refs/heads/${GitHubBranch}"',
        ):
            self.assertIn(required, text)
        self.assertNotIn("AdministratorAccess", text)
        self.assertNotIn("refs/heads/*", text)

    def test_bootstrap_scopes_deployment_and_artifact_access(self):
        text = (ROOT / "infra" / "bootstrap.yaml").read_text(encoding="utf-8")

        for required in (
            "Type: AWS::IAM::OIDCProvider",
            "Type: AWS::S3::Bucket",
            "BlockPublicAcls: true",
            "BlockPublicPolicy: true",
            "IgnorePublicAcls: true",
            "RestrictPublicBuckets: true",
            "SSEAlgorithm: AES256",
            "ExpirationInDays: 30",
            "Action: ssm:PutParameter",
            "parameter/okx-btc-report/prod/*",
            "Action: iam:PassRole",
            "GitHubDeployRoleArn:",
            "CloudFormationExecutionRoleArn:",
            "ArtifactBucketName:",
            "AwsAccountId:",
        ):
            self.assertIn(required, text)
        self.assertNotIn("Action: '*'", text)

    def test_bootstrap_execution_role_can_expand_sam_transform(self):
        text = (ROOT / "infra" / "bootstrap.yaml").read_text(encoding="utf-8")

        self.assertIn("Sid: UseServerlessTransform", text)
        self.assertIn("Action: cloudformation:CreateChangeSet", text)
        self.assertIn(
            "cloudformation:ap-southeast-1:aws:transform/Serverless-2016-10-31",
            text,
        )

    def test_budget_alert_thresholds_are_configurable(self):
        text = (ROOT / "infra" / "budget.yaml").read_text(encoding="utf-8")
        parameter_section = text.split("Resources:", 1)[0]

        for required in (
            "Type: AWS::Budgets::Budget",
            "MonthlyBudgetAmount:",
            "ActualThresholdPercent:",
            "ForecastThresholdAmount:",
            "Amount: !Ref MonthlyBudgetAmount",
            "NotificationType: ACTUAL",
            "Threshold: !Ref ActualThresholdPercent",
            "ThresholdType: PERCENTAGE",
            "NotificationType: FORECASTED",
            "Threshold: !Ref ForecastThresholdAmount",
            "ThresholdType: ABSOLUTE_VALUE",
            "SubscriptionType: EMAIL",
        ):
            self.assertIn(required, text)
        alert_parameter = parameter_section.split("AlertEmail:", 1)[1].split(
            "MonthlyBudgetAmount:", 1
        )[0]
        self.assertNotIn("Default:", alert_parameter)
        self.assertNotIn("Default:", parameter_section)

    def test_deploy_workflow_uses_oidc_without_long_lived_aws_keys(self):
        text = (
            ROOT / "examples" / "github-actions" / "deploy-aws.yml"
        ).read_text(encoding="utf-8")

        for required in (
            "id-token: write",
            "contents: read",
            "role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}",
            "if: vars.AWS_DEPLOY_ROLE_ARN != ''",
            "uses: aws-actions/setup-sam@v2",
            "uses: aws-actions/configure-aws-credentials@v6",
            "sam validate --lint",
            "sam build",
            "--role-arn \"$AWS_CLOUDFORMATION_ROLE_ARN\"",
            "--s3-bucket \"$AWS_ARTIFACT_BUCKET\"",
            "--region us-east-1",
            "REPORT_RECIPIENT: ${{ secrets.REPORT_RECIPIENT }}",
            "DCA_START_DATE: ${{ secrets.DCA_START_DATE }}",
            "DCA_DAILY_AMOUNT: ${{ secrets.DCA_DAILY_AMOUNT }}",
            '"DcaStartDate=$DCA_START_DATE"',
            '"DcaDailyAmount=$DCA_DAILY_AMOUNT"',
            "MONTHLY_BUDGET_AMOUNT: ${{ vars.MONTHLY_BUDGET_AMOUNT }}",
            "ACTUAL_THRESHOLD_PERCENT: ${{ vars.ACTUAL_THRESHOLD_PERCENT }}",
            "FORECAST_THRESHOLD_AMOUNT: ${{ vars.FORECAST_THRESHOLD_AMOUNT }}",
            '"MonthlyBudgetAmount=$MONTHLY_BUDGET_AMOUNT"',
            '"ActualThresholdPercent=$ACTUAL_THRESHOLD_PERCENT"',
            '"ForecastThresholdAmount=$FORECAST_THRESHOLD_AMOUNT"',
        ):
            self.assertIn(required, text)
        self.assertNotIn("AWS_ACCESS_KEY_ID", text)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", text)

    def test_sam_rejects_zero_dca_daily_amount(self):
        text = (ROOT / "template.yaml").read_text(encoding="utf-8")

        self.assertIn(
            'AllowedPattern: "^(?:[1-9][0-9]*(?:\\\\.[0-9]+)?|0\\\\.[0-9]*[1-9][0-9]*)$"',
            text,
        )

    def test_direct_send_workflow_is_manual_only(self):
        text = (
            ROOT / "examples" / "github-actions" / "daily-okx-btc-report.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("workflow_dispatch:", text)
        self.assertIn("REPORT_RECIPIENT: ${{ secrets.REPORT_RECIPIENT }}", text)
        self.assertIn("DCA_START_DATE: ${{ secrets.DCA_START_DATE }}", text)
        self.assertIn("DCA_DAILY_AMOUNT: ${{ secrets.DCA_DAILY_AMOUNT }}", text)
        self.assertNotIn("schedule:", text)
        self.assertNotIn('cron: "30 4 * * *"', text)

    def test_deploy_workflow_syncs_every_secret_to_fixed_ssm_paths(self):
        text = (
            ROOT / "examples" / "github-actions" / "deploy-aws.yml"
        ).read_text(encoding="utf-8")

        for env_name, path in (
            ("OKX_API_KEY", "/okx-btc-report/prod/okx-api-key"),
            ("OKX_API_SECRET", "/okx-btc-report/prod/okx-api-secret"),
            ("OKX_API_PASSPHRASE", "/okx-btc-report/prod/okx-api-passphrase"),
            ("GMAIL_USER", "/okx-btc-report/prod/gmail-user"),
            ("GMAIL_APP_PASSWORD", "/okx-btc-report/prod/gmail-app-password"),
        ):
            self.assertIn(env_name, text)
            self.assertIn(path, text)
        self.assertIn("--type SecureString", text)

    def test_public_repository_has_no_active_workflows(self):
        self.assertFalse((ROOT / ".github" / "workflows").exists())
        for name in ("daily-okx-btc-report.yml", "deploy-aws.yml"):
            text = (
                ROOT / "examples" / "github-actions" / name
            ).read_text(encoding="utf-8")
            self.assertIn("Inert example", text)


if __name__ == "__main__":
    unittest.main()
