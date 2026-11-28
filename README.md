Rewrote the 'from scratch' coding agent from the Stanford CS146S Fall 2026 course (https://themodernsoftware.dev) to use Apple's on-device Foundation Models (fm). You need to run this in python3 environment with the 'fm' command line working. Unfortunately, the fm model isn't very good at coding and can't seem to make anything beyond a hello world app so I created a version that uses MLX local models and picked mlx-community/Qwen3-8B-4bit and it seems to work well. I also changed it to output all it's thinking.

Original Coding Agent (also in /original/coding_agent_from_scratch.py):
https://drive.google.com/file/d/1DxKa_autBOu9s8DvItodgUAwH_pBg7aR/view

Youtube Video showing the original coding agent build:
https://youtube.com/watch?v=s7ZzkdvCMDY
