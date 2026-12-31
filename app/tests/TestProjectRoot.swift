// Synthetic project discovery only; no real user paths or app launch.
import Foundation

@main struct TestProjectRoot {
    static func main() throws {
        let fm=FileManager.default
        let fixture=fm.temporaryDirectory.appendingPathComponent("sg-project-test-\(UUID().uuidString)",isDirectory:true)
        try fm.createDirectory(at:fixture,withIntermediateDirectories:true)
        defer {try? fm.removeItem(at:fixture)}
        func folder(_ name:String,_ parent:URL) throws -> URL {
            let path=parent.appendingPathComponent(name,isDirectory:true)
            try fm.createDirectory(at:path,withIntermediateDirectories:true)
            return path
        }
        func matches(_ a:URL,_ b:URL) -> Bool {ProjectFolders.canonical(a).path==ProjectFolders.canonical(b).path}
        let project=try folder("existing project",fixture)
        let models=try folder("models",project)
        try Data().write(to:models.appendingPathComponent(".pih3.lock"))
        _=try folder("StargateRuntime",project)
        let outputs=try folder("outputs",project)
        _=try folder("Stargate",outputs)
        let worktree=try folder("source-worktree",project)
        try "gitdir: demo".write(to:worktree.appendingPathComponent(".git"),atomically:true,encoding:.utf8)
        let app=try folder("app",worktree)
        try Data().write(to:app.appendingPathComponent("pipeline.py"))
        _=try folder("StargateRuntime",worktree)
        _=try folder("outputs/Stargate",worktree)
        // The failed candidate had a runtime/history and stale bookmark, but it
        // must resolve to the actual parent project and never be opened itself.
        precondition(!ProjectFolders.existingProject(worktree))
        precondition(!ProjectFolders.selectable(worktree))
        precondition(matches(ProjectFolders.suggestedRoot(container:worktree,remembered:worktree),project))
        precondition(matches(ProjectFolders.legacyModelDirectory(container:worktree)!,models))
        precondition(matches(ProjectFolders.suggestedRoot(container:project,remembered:worktree),project))
        // A manually created empty model folder must not make the nested
        // checkout the default project over its real parent.
        _=try folder("models",worktree)
        precondition(matches(ProjectFolders.suggestedRoot(container:worktree),project))
        let standalone=try folder("another app location",fixture)
        precondition(matches(ProjectFolders.suggestedRoot(container:standalone,remembered:project),project))
        precondition(ProjectFolders.selectable(standalone))
        precondition(matches(ProjectFolders.suggestedRoot(container:standalone),standalone))
        let link=fixture.appendingPathComponent("linked-project")
        try fm.createSymbolicLink(at:link,withDestinationURL:project)
        precondition(matches(ProjectFolders.suggestedRoot(container:link),project))
        let layout=ProjectFolders(project)
        precondition(matches(layout.runtime,project.appendingPathComponent("StargateRuntime")))
        precondition(matches(layout.history,outputs.appendingPathComponent("Stargate")))
        print("PASS · existing project, source worktree/stale bookmark, separate app location, fresh project and symlink")
    }
}
