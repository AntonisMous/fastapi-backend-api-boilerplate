# Middleware

This folder contains application-wide middleware components.

Middleware are used to process requests and responses globally before they reach the route handlers or after the response is created.

Typical use cases:
- Correlation ID management for tracing and observability
- Authentication and authorization hooks
- Request/response validation or transformation
- Logging and monitoring enhancements
- Rate limiting or security-related middlewares

## Current Middlewares

- **CorrelationIdMiddleware**: 
  - Extracts or generates a correlation ID for each request.
  - Stores the ID in a context variable for safe async access.
  - Attaches the ID to outgoing logs and HTTP responses for full traceability.

## Adding New Middleware

When adding new middleware:
1. Create a new Python module inside this folder (e.g., `authentication.py`).
2. Follow the structure of using `BaseHTTPMiddleware` where appropriate.
3. Update the main application (`main.py`) to register the new middleware.

---
