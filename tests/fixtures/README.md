# Test fixtures

Only invented text goes here. Write short made-up Hindi, Sanskrit-like and English strings for tests.

Never copy a mantra, a commentary passage, a study card or a question-and-answer set from the library into this folder. The repo guard fails the build if a file holds a large amount of Indic text.

Tests that need the real library are marked `@pytest.mark.data`. They read from `../vedic-local` and never run in CI.
