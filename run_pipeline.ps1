<#
.SYNOPSIS
《孙悟空大战二郎神》30秒短片本地自动化流水线启动器

.EXAMPLE
.\run_pipeline.ps1 -Step build -BlenderExe "D:\Blender\blender.exe"
.\run_pipeline.ps1 -Step bake -BlenderExe "D:\Blender\blender.exe"
.\run_pipeline.ps1 -Step preview -Shot shot_01 -BlenderExe "D:\Blender\blender.exe"
.\run_pipeline.ps1 -Step render -Shot all -BlenderExe "D:\Blender\blender.exe"
.\run_pipeline.ps1 -Step assemble -BlenderExe "D:\Blender\blender.exe"
#>

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("build", "bake", "preview", "render", "assemble")]
    [string]$Step,

    [ValidateSet("all", "shot_01", "shot_02", "shot_03", "shot_04")]
    [string]$Shot = "all",

    [string]$BlenderExe = "D:\software\blender\blender.exe"
)

$ErrorActionPreference = "Stop"
$SceneFile = Join-Path $PSScriptRoot "scenes\main_battle.blend"

switch ($Step) {
    "build" {
        & $BlenderExe --background --python (Join-Path $PSScriptRoot "scripts\build_starter_scene.py")
    }
    "bake" {
        & $BlenderExe $SceneFile --background --python (Join-Path $PSScriptRoot "scripts\blender_nla_and_bake.py") -- --bake
    }
    "preview" {
        & $BlenderExe $SceneFile --background --python (Join-Path $PSScriptRoot "scripts\blender_render_pipeline.py") -- --shot $Shot --preview
    }
    "render" {
        & $BlenderExe $SceneFile --background --python (Join-Path $PSScriptRoot "scripts\blender_render_pipeline.py") -- --shot $Shot
    }
    "assemble" {
        & $BlenderExe --background --python (Join-Path $PSScriptRoot "scripts\assemble_video.py")
    }
}
