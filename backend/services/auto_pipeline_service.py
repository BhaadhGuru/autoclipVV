"""
自动化流水线启动服务
当新项目创建后自动启动视频处理流水线
"""

import logging
import asyncio
from typing import Dict, Any, Optional
from datetime import datetime
from pathlib import Path
from sqlalchemy.orm import Session
from backend.core.database import SessionLocal, session_scope
from backend.models.project import Project, ProjectStatus
from backend.models.task import Task, TaskStatus
from backend.services.progress_update_service import progress_update_service
# from backend.services.pipeline_adapter import PipelineAdapter  # 临时注释，文件不存在
from backend.utils.task_submission_utils import submit_video_pipeline_task

logger = logging.getLogger(__name__)

class AutoPipelineService:
    """自动化流水线启动服务"""
    
    def __init__(self):
        self.processing_projects = set()
    
    async def auto_start_pipeline(self, project_id: str) -> Dict[str, Any]:
        """
        自动启动项目流水线处理
        
        Args:
            project_id: 项目ID
            
        Returns:
            启动结果
        """
        try:
            logger.info(f"Auto-starting project pipeline: {project_id}")
            
            # 检查项目是否已经在处理中
            if project_id in self.processing_projects:
                logger.warning(f"Project {project_id} is already processing; skipping")
                return {"status": "skipped", "message": "项目已在处理中"}
            
            # 标记项目为处理中
            self.processing_projects.add(project_id)
            
            # 获取项目信息
            db = SessionLocal()
            try:
                project = db.query(Project).filter(Project.id == project_id).first()
                if not project:
                    raise ValueError(f"项目 {project_id} 不存在")
                
                # 检查项目状态
                if project.status != ProjectStatus.PENDING:
                    logger.info(f"Project {project_id} status is {project.status}; skipping auto-start")
                    return {"status": "skipped", "message": f"项目状态为 {project.status}"}
                
                # 检查项目文件
                if not project.video_path:
                    raise ValueError(f"项目 {project_id} 没有视频文件")
                
                # 查找字幕文件
                srt_file = self._find_srt_file(project_id)
                if not srt_file:
                    logger.warning(f"No subtitle file found for project {project_id}; will attempt auto-generation")
                
                # 检查是否已有正在运行的任务
                existing_task = db.query(Task).filter(
                    Task.project_id == project_id,
                    Task.name == "自动视频处理流水线",
                    Task.status.in_([TaskStatus.PENDING, TaskStatus.RUNNING])
                ).first()
                
                if existing_task:
                    # 使用现有任务
                    task = existing_task
                    logger.info(f"Using existing task: {task.id}")
                else:
                    # 创建新任务记录
                    task = self._create_processing_task(db, project_id)
                    if not task:
                        raise ValueError("创建任务记录失败")
                
                # 更新项目状态
                project.status = ProjectStatus.PROCESSING
                project.updated_at = datetime.utcnow()
                db.commit()
                task_pk = task.id

                logger.info(f"Project {project_id} status updated to processing")
            finally:
                db.close()

            # 桌面端 Celery 可能就在这次调用里把流水线跑完。会话必须先关掉。
            await progress_update_service.start_progress_monitoring(task_pk)

            logger.info(f"Preparing to submit Celery task: {project_id}")

            from ..core.config import get_data_directory
            data_dir = get_data_directory()
            project_dir = Path(data_dir) / "projects" / project_id
            input_video_path = str(project_dir / "raw" / "input.mp4")
            input_srt_path = str(project_dir / "raw" / "input.srt")

            if not Path(input_video_path).exists():
                raise ValueError(f"视频文件不存在: {input_video_path}")

            logger.info(f"Video file: {input_video_path}")
            logger.info(f"Subtitle file: {input_srt_path if Path(input_srt_path).exists() else 'missing'}")

            task_result = submit_video_pipeline_task(project_id, input_video_path, input_srt_path)
            logger.info(f"Celery task submission result: {task_result}")

            with session_scope() as db:
                task = db.query(Task).filter(Task.id == task_pk).first()
                if not task_result.get('success'):
                    error_msg = task_result.get('error', '未知错误')
                    raise ValueError(f"提交Celery任务失败: {error_msg}")

                celery_task_id = task_result['task_id']
                logger.info(f"Celery task submitted: {celery_task_id}")
                if task:
                    task.celery_task_id = celery_task_id
                    task.status = TaskStatus.RUNNING
                    task.started_at = datetime.utcnow()
                    db.commit()

                return {
                    "status": "started",
                    "message": "流水线处理已启动",
                    "project_id": project_id,
                    "task_id": task_pk,
                    "celery_task_id": celery_task_id
                }
                
        except Exception as e:
            logger.error(f"Failed to auto-start pipeline: {e}")
            # 移除处理中标记
            self.processing_projects.discard(project_id)
            
            # 更新项目状态为失败
            await self._mark_project_failed(project_id, str(e))
            
            return {"status": "failed", "message": f"启动失败: {str(e)}"}
    
    def _find_srt_file(self, project_id: str) -> Optional[str]:
        """查找项目的字幕文件"""
        try:
            from ..core.path_utils import get_project_directory
            project_dir = get_project_directory(project_id)
            
            # 查找可能的字幕文件
            srt_files = list(project_dir.glob("**/*.srt"))
            if srt_files:
                return str(srt_files[0])
            
            # 查找原始目录
            raw_dir = project_dir / "raw"
            if raw_dir.exists():
                srt_files = list(raw_dir.glob("*.srt"))
                if srt_files:
                    return str(srt_files[0])
            
            return None
            
        except Exception as e:
            logger.warning(f"Failed to locate subtitle file: {e}")
            return None
    
    def _create_processing_task(self, db: Session, project_id: str) -> Optional[Task]:
        """创建处理任务记录"""
        try:
            task = Task(
                project_id=project_id,
                name="自动视频处理流水线",
                task_type="video_processing",
                status=TaskStatus.PENDING,
                progress=0.0,
                current_step="初始化",
                priority=0,
                metadata={
                    "auto_started": True,
                    "started_at": datetime.utcnow().isoformat()
                }
            )
            
            db.add(task)
            db.commit()
            db.refresh(task)
            
            logger.info(f"Created processing task: {task.id}")
            return task
            
        except Exception as e:
            logger.error(f"Failed to create task record: {e}")
            db.rollback()
            return None
    
    async def _mark_project_failed(self, project_id: str, error_message: str):
        """标记项目为失败状态"""
        try:
            db = SessionLocal()
            try:
                project = db.query(Project).filter(Project.id == project_id).first()
                if project:
                    project.status = ProjectStatus.FAILED
                    project.updated_at = datetime.utcnow()
                    db.commit()
                    logger.info(f"Project {project_id} marked as failed")
                    
                    # 从处理中项目集合中移除
                    self.processing_projects.discard(project_id)
                    logger.info(f"Project {project_id} removed from processing set")
            finally:
                db.close()
        except Exception as e:
            logger.error(f"Error marking project failed: {e}")
    
    async def check_and_restart_failed_pipelines(self):
        """检查并重启失败的流水线"""
        try:
            db = SessionLocal()
            try:
                # 查找失败的项目
                failed_projects = db.query(Project).filter(
                    Project.status == ProjectStatus.FAILED
                ).all()
                
                for project in failed_projects:
                    logger.info(f"Checking failed project: {project.id}")
                    
                    # 检查是否有未完成的任务
                    incomplete_tasks = db.query(Task).filter(
                        Task.project_id == project.id,
                        Task.status.in_([TaskStatus.PENDING, TaskStatus.RUNNING])
                    ).all()
                    
                    if not incomplete_tasks:
                        logger.info(f"Project {project.id} has no unfinished tasks; attempting restart")
                        await self.auto_start_pipeline(project.id)
                    else:
                        logger.info(f"Project {project.id} still has unfinished tasks; skipping restart")
                        
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"Error checking failed pipelines: {e}")
    
    async def auto_start_all_pending_pipelines(self):
        """自动启动所有等待中的流水线"""
        try:
            db = SessionLocal()
            try:
                # 查找所有等待中的项目
                pending_projects = db.query(Project).filter(
                    Project.status == ProjectStatus.PENDING
                ).all()
                
                logger.info(f"Found {len(pending_projects)} pending projects")
                
                for project in pending_projects:
                    try:
                        logger.info(f"Auto-starting project pipeline: {project.id}")
                        result = await self.auto_start_pipeline(project.id)
                        logger.info(f"Project {project.id} start result: {result}")
                        
                        # 避免同时启动太多项目
                        await asyncio.sleep(1)
                        
                    except Exception as e:
                        logger.error(f"Failed to auto-start project {project.id}: {e}")
                        continue
                        
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"Error auto-starting pending pipelines: {e}")
    
    def get_processing_status(self) -> Dict[str, Any]:
        """获取处理状态"""
        return {
            "processing_projects": list(self.processing_projects),
            "total_processing": len(self.processing_projects)
        }

# 全局实例
auto_pipeline_service = AutoPipelineService()
