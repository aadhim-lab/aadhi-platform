# Shared proxy settings for the Aadhi platform. Agent runs and app builds can take minutes.
proxy_pass http://aadhi_platform;
proxy_http_version 1.1;
proxy_set_header Host $host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection $aadhi_connection_upgrade;
proxy_read_timeout 330s;
proxy_send_timeout 330s;
client_max_body_size 45m;  # Social Media Agent: videos up to 40 MB; AI files: 15 MB arrive base64-encoded (~20 MB)
