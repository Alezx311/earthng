# Тест: локальна Qwen4-35B-A3B будує деталь CarNG через Sculta

Питання тесту: чи може локальна модель на орендованому GPU зібрати окрему складну деталь
(колісний диск) без Claude, і скільки це коштує за годину.

## Як запустити (RunPod)
1. Deploy pod: L40S 48 ГБ (або RTX PRO 4500 32 ГБ для 4 біт), шаблон RunPod PyTorch,
   container disk 80 ГБ, мережевий том не потрібен.
2. Connect → Web Terminal, вставити:

   ```bash
   cd /workspace && curl -fsSLO "https://raw.githubusercontent.com/Alezx311/earthng/gpu/qwen-sculta/earthng/gpu_lab/qwen_sculta/{setup.sh,agent.py,task_rim.md}" && bash setup.sh Q4_K_M && /workspace/venv/bin/python agent.py task_rim.md
   ```
3. Результат: `/workspace/carng-parts/rim.png`, `rim.glb`, звіт `/workspace/logs/report.json`,
   час і пам'ять — `/workspace/logs/timings.txt`.
4. Після тесту pod — Terminate, щоб не платити далі.

## Успіх
Одна замкнена сітка (WT=ok, NM=0, B=0, одна деталь), розміри в межах 1 мм, не більше 10 викликів,
менше 15 хвилин на деталь.

## Що відомо заздалегідь
- Sculta 0.6.0 (GPL-3.0) перевірено на CPU без GPU: `eval --strict` + рендер 4 видів працює за ~60 мс.
- У Sculta є граматика GBNF (`sculta spec --gbnf`) для обмеженого декодування в llama.cpp,
  якщо модель робитиме синтаксичні помилки.
