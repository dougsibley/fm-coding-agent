Rewrote the 'from scratch' coding agent from the Stanford CS146S Fall 2026 course (https://themodernsoftware.dev) to use Apple's on-device Foundation Models (fm). You need to run this in python3 environment with the 'fm' command line working. 

Unfortunately, the fm model isn't very good at coding and can't seem to make anything beyond a dead simple hello world app.

Thus, I created a version that uses MLX local models and picked mlx-community/Qwen3-8B-4bit and it seems to work well. I also changed it to output all it's thinking. It can do more so made a hello world where you could pick a language. When I tried anything more complex, it crashed out.

Finally, I updated it to use Claude and it made the test/helloworld_geo.py which gets the user's country and says hello world in the three most popular languages in the user's current country based on IP. 

Original Coding Agent (also in /original/coding_agent_from_scratch.py) using OpenAI:
https://drive.google.com/file/d/1DxKa_autBOu9s8DvItodgUAwH_pBg7aR/view

Youtube Video showing the original coding agent build:
https://youtube.com/watch?v=s7ZzkdvCMDY
