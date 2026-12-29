import Foundation
@main
struct TestTaskLog {
    static func main() {
        let s=LogSnapshot.parse("PROGRESS text encoder 1/50\nPROGRESS denoise enqueue 17/20\n", result:false)
        precondition(s.stage.contains("17/20") && s.fraction==0.85 && !s.ended)
        let i=LogSnapshot.parse("STAGE MLX\nPROGRESS 图片采样 12/25",result:false)
        precondition(i.stage.contains("图片采样") && i.fraction==0.48)
        precondition(LogSnapshot.parse("STAGE 导出 1920 × 1080\n",result:false).stage.hasPrefix("导出"))
        precondition(LogSnapshot.parse("PROGRESS audio VAE 1/1\nERROR disk",result:false).stage=="生成失败")
        precondition(LogSnapshot.parse("old",result:false,cancelled:true).stage=="已停止")
        precondition(LogSnapshot.parse("old",result:true).stage=="已完成")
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
        print("Task log checks passed")
    }
}
