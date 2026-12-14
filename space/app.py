# Hugging Face Spaces entry point. Everything lives in the partscribe package.
from partscribe.web import build_demo

demo = build_demo()
demo.queue().launch()
