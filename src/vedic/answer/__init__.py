"""The answer pipeline: exact resolvers, plan, read, write, check, decide.

Each stage is a plain function that takes frozen values and returns new ones. The order of
stages and what each one is given are described in docs/ARCHITECTURE.md.
"""
