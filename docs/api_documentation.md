# API documentation

FastAPI also exposes interactive OpenAPI documentation at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Provider and demo-mode status |
| GET | `/api/menu` | Available menu catalog |
| POST | `/api/menu` | Add a menu item |
| PATCH | `/api/menu/{id}` | Edit menu metadata |
| PATCH | `/api/menu/{id}/availability` | Mark an item available/unavailable |
| GET | `/api/orders` | Orders, optionally filtered by status |
| POST | `/api/orders` | Create an order from menu names and quantities |
| PATCH | `/api/orders/{id}/items/{item_id}` | Move an item through Preparing, Ready, and Completed |
| PATCH | `/api/orders/{id}/priority` | Set Normal or Urgent priority |
| GET | `/api/stations` | Routed station queues and delays |
| GET | `/api/analytics` | Persisted operational statistics |
| GET | `/api/activity` | Audited command history |
| POST | `/api/voice/parse` | Parse without executing |
| POST | `/api/voice/command` | Validate, confirm, execute, and broadcast |
| WS | `/ws` | Order update notifications |

Cancellation commands return `requires_confirmation: true` until the same command is submitted with `confirmed: true`.
