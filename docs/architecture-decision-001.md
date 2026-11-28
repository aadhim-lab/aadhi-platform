# ADR 001: Fresh implementation

Decision: build a new integrated AADHI platform without importing the legacy /opt/aadhi source. Preserve the existing deployment and data until explicit migration approval and validated replacement. Keep all 159 catalogue roles and prior requirements. Develop and test in isolation; use distinct compose project names, storage volumes and ports. No production DNS cutover before acceptance. Payment provider remains undecided and live billing disabled. Existing Ollama remains in place; use encrypted private connectivity for new services.

Status: accepted by user; implementation and validation pending.
