import AppKit
@main
struct TestTaskLog {
    @MainActor static func main() {
        let s=LogSnapshot.parse("PROGRESS text encoder 1/50\nPROGRESS denoise enqueue 17/20\n", result:false)
        precondition(s.stage.contains("17/20") && s.fraction==0.85 && !s.ended)
        let i=LogSnapshot.parse("STAGE MLX\nPROGRESS 图片采样 12/25",result:false)
        precondition(i.stage.contains("图片采样") && i.fraction==0.48)
        precondition(LogSnapshot.parse("STAGE 导出 1920 × 1080\n",result:false).stage.hasPrefix("导出"))
        precondition(LogSnapshot.parse("PROGRESS audio VAE 1/1\nERROR disk",result:false).stage=="生成失败")
        let diagnostic="STAGE Hyperstack SSH · 错误诊断 · H3 sampling · 张量数据类型不匹配 / Tensor dtype mismatch (RuntimeError) · float32 → bfloat16"
        let diagnosticStage=LogSnapshot.parse(diagnostic,result:false)
        precondition(diagnosticStage.stage.contains("Tensor dtype mismatch") && !diagnosticStage.ended)
        let terminal=diagnostic+"\nSTAGE Hyperstack SSH · 已确认本次远端任务清理完成\nERROR 远端推理失败"
        precondition(LogSnapshot.parse(terminal,result:false).stage=="生成失败")
        precondition(LogSnapshot.parse(terminal,result:false,cancelled:true).stage=="已停止")
        precondition(LogSnapshot.parse("old",result:false,cancelled:true).stage=="已停止")
        precondition(LogSnapshot.parse("old",result:true).stage=="已完成")
        precondition(LogSnapshot.parse("STAGE 导出\nERROR disk full",result:true).stage=="生成失败")
        precondition(LogSnapshot.parse("ERROR old\nRESULT video",result:true).stage=="已完成")
        precondition(LogSnapshot.parse("",result:false).fraction==nil)
        let q=LogSnapshot.parse("STAGE 排队中 · 前方 1 项 · 视频 · 采样已提交 9/20",result:false)
        precondition(q.stage.contains("前方 1 项") && q.stage.contains("9/20") && q.fraction==nil && !q.ended)
        let decode=LogSnapshot.parse("PROGRESS 图片采样 40/40\nSTAGE 解码图片",result:false)
        precondition(decode.stage=="解码图片" && decode.fraction==nil && !decode.ended)
        let info=["CFBundleShortVersionString":"2.7.1","CFBundleVersion":"89"]
        precondition(InterfaceLanguage.chinese.version(info) == "版本 2.7.1（构建号 89）")
        precondition(InterfaceLanguage.english.version(info) == "Version 2.7.1 (Build 89)")
        precondition(InterfaceLanguage(rawValue:"invalid") == nil)
        precondition(InterfaceLanguage.chinese.stage(q.stage) == q.stage)
        let logs=(0..<55).map{URL(fileURLWithPath:"/history/job-\($0)/render.log")}
        let old=LogHistorySelection(sorted:logs,job:"job-53")
        precondition(old.paths.count==41 && old.paths[old.index!]==logs[53])
        let newest=LogHistorySelection(sorted:logs,job:"job-0")
        precondition(newest.paths.count==40 && newest.index==0)
        let other=URL(fileURLWithPath:"/history/another-instance/render.log")
        let newer=LogHistorySelection(sorted:[other]+logs,job:"job-53")
        precondition(newer.paths[newer.index!]==logs[53])
        precondition(LogHistorySelection(sorted:logs,job:nil).index==nil)
        precondition(LogHistorySelection(sorted:logs,job:"not-written-yet").index==nil)
        precondition(LogHistorySelection(sorted:[],job:"job-0").index==nil)
        let reply=try! JSONDecoder().decode(LogFocus.self,from:Data(#"{"job":"job-53","status":"running"}"#.utf8))
        precondition(reply.job=="job-53" && reply.status=="running")
        if CommandLine.arguments.contains("--window-check") {
            _=NSApplication.shared.setActivationPolicy(.prohibited)
            let viewer=TaskLog(FileManager.default.temporaryDirectory,endpoint:{ nil })
            viewer.updateLanguage() // No menu item exists before initial setup.
            viewer.close()
        }
        print("Task log checks passed")
    }
}
