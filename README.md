# OrderFlow — Intelligent Order Processing System

An intelligent order processing and workflow automation system built using React, Python AWS Lambda functions, and AWS Step Functions.

## Documentation

- [Architecture Overview](docs/architecture.md)
- [API & Data Contracts](docs/api-contract.md)
- [Canonical Order JSON Schema](docs/schemas/order.schema.json)
- [Product Catalog Definition](docs/schemas/catalog.json)

## Local Verification

### Backend Unit Tests

```bash
python -B -m unittest discover -s tests -v
```

### Frontend Lint & Build

```bash
cd frontend
npm run lint
npm run build
```
