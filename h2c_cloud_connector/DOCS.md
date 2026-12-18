# H2C Cloud Connector — documentation

## First installation

Add this repository URL to the Home Assistant App Store:

`https://github.com/Maverick886/-h2c-cloud-connector`

Install **H2C Cloud Connector**. The first install builds the Docker image locally on the Home Assistant host. On a Raspberry Pi 4 this may take a few minutes.

For the first test, leave the Bambu Cloud access token empty. Start the add-on and confirm that the log says the service is listening on port 8099.

## Health check

Open this URL from a device on the same home network, replacing the host with your Home Assistant host address:

`http://HOME_ASSISTANT_IP:8099/health`

Expected response:

```json
{"status":"ok","service":"h2c-cloud-connector","cloud_configured":false}
```

## Cloud device discovery

Do not enter a token until we have confirmed the service starts correctly. The token field is a password field in the add-on configuration. Never share the token in chat, screenshots, logs, or GitHub.

Cloud API compatibility is still experimental and must be validated against the user's Bambu account before relying on device results.
