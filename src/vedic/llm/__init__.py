"""Session D builds this first (task D0.1). The only package allowed to call Claude or Gemini.

Every other module asks this gateway. It adds the model ID from config/models.yaml, the prompt
version, retries, a time limit, token and cost logging, and the daily spend cap.
"""
