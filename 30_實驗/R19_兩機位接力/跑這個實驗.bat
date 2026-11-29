@echo off
chcp 65001 >nul
rem R19 步驟 2：開發窗 P1 兩段（轉角 tpej_1782、終點 tpe2j_3720）用定版 GLOBAL_v3_1 原樣跑（正式流程，CPU OCR）。
rem 必須在主工作目錄 Z:\雲科專題 執行（片段在主工作目錄的 20_測試基準\clips；MANIFEST 要先合併 R19 步驟 1 的登記）。
rem 預估約 40 分鐘；一次只跑一個實驗，跑之前先確認沒有別的 GPU 實驗在跑。
echo 開始時間：%date% %time%
call "%~dp0..\跑實驗.bat" R19_兩機位接力 GLOBAL_v3_1 tpej_1782 tpe2j_3720
echo 結束時間：%date% %time%
