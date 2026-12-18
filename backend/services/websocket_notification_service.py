"""
WebSocket通知服务
提供实时通知功能
"""

import logging
from typing import Dict, Any, Optional
from datetime import datetime

from ..core.websocket_manager import manager, WebSocketMessage

logger = logging.getLogger(__name__)

class WebSocketNotificationService:
    """WebSocket通知服务"""
    
    @staticmethod
    async def send_task_update(task_id: str, status: str, progress: Optional[int] = None,
                              message: Optional[str] = None, error: Optional[str] = None):
        """发送任务更新通知"""
        try:
            notification = WebSocketMessage.create_task_update(
                task_id=task_id,
                status=status,
                progress=progress,
                message=message,
                error=error
            )
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            
            # 同时发送给特定任务主题的订阅者
            topic = f"task_{task_id}"
            await manager.broadcast_to_topic(notification, topic)
            
            logger.info(f"Task update notification sent: {task_id} - {status}")
            
        except Exception as e:
            logger.error(f"Failed to send task update notification: {e}")
    
    @staticmethod
    async def send_project_update(project_id: str, status: str, progress: Optional[int] = None,
                                message: Optional[str] = None):
        """发送项目更新通知"""
        try:
            notification = WebSocketMessage.create_project_update(
                project_id=project_id,
                status=status,
                progress=progress,
                message=message
            )
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            
            # 同时发送给特定项目主题的订阅者
            topic = f"project_{project_id}"
            await manager.broadcast_to_topic(notification, topic)
            
            logger.info(f"Project update notification sent: {project_id} - {status}")
            
        except Exception as e:
            logger.error(f"Failed to send project update notification: {e}")
    
    @staticmethod
    async def send_system_notification(notification_type: str, title: str, message: str,
                                     level: str = "info"):
        """发送系统通知"""
        try:
            notification = WebSocketMessage.create_system_notification(
                notification_type=notification_type,
                title=title,
                message=message,
                level=level
            )
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            
            logger.info(f"System notification sent: {title} - {message}")
            
        except Exception as e:
            logger.error(f"Failed to send system notification: {e}")
    
    @staticmethod
    async def send_error_notification(error_type: str, error_message: str,
                                    details: Optional[Dict[str, Any]] = None):
        """发送错误通知"""
        try:
            notification = WebSocketMessage.create_error_notification(
                error_type=error_type,
                error_message=error_message,
                details=details
            )
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            
            logger.error(f"Error notification sent: {error_type} - {error_message}")
            
        except Exception as e:
            logger.error(f"Failed to send error notification: {e}")
    
    @staticmethod
    async def send_processing_start(project_id: str, task_id: str):
        """发送处理开始通知"""
        try:
            notification = WebSocketMessage.create_task_update(
                task_id=task_id,
                status="running",
                progress=0,
                message="开始处理项目"
            )
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            
            # 同时发送给特定项目主题的订阅者
            topic = f"project_{project_id}"
            await manager.broadcast_to_topic(notification, topic)
            
            logger.info(f"Processing started notification sent: {project_id} - {task_id}")
            
        except Exception as e:
            logger.error(f"Failed to send processing started notification: {e}")
    
    @staticmethod
    async def send_processing_progress(project_id: str, task_id: str, progress: int, message: str, 
                                     current_step: int = 0, total_steps: int = 6, step_name: str = ""):
        """发送处理进度通知"""
        try:
            # 创建增强的进度更新消息
            notification = {
                'type': 'task_progress_update',
                'task_id': task_id,
                'project_id': project_id,
                'status': 'running',
                'progress': progress,
                'current_step': current_step,
                'total_steps': total_steps,
                'step_name': step_name,
                'message': message,
                'timestamp': datetime.utcnow().isoformat()
            }
            
            logger.info(f"Sending progress notification: {notification}")
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            logger.info(f"Broadcast progress notification to all users: {notification}")
            
            # 同时发送给特定项目主题的订阅者
            topic = f"project_{project_id}"
            await manager.broadcast_to_topic(notification, topic)
            logger.info(f"Sent progress notification to topic {topic} subscribers: {notification}")
            
            logger.info(f"Processing progress notification sent: {project_id} - {task_id} - {progress}% - {step_name}")
            
        except Exception as e:
            logger.error(f"Failed to send processing progress notification: {e}")
            import traceback
            logger.error(f"Error details: {traceback.format_exc()}")
    
    @staticmethod
    async def send_processing_complete(project_id: str, task_id: str, result: dict):
        """发送处理完成通知"""
        try:
            notification = WebSocketMessage.create_task_update(
                task_id=task_id,
                status="completed",
                progress=100,
                message="项目处理完成"
            )
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            
            # 同时发送给特定项目主题的订阅者
            topic = f"project_{project_id}"
            await manager.broadcast_to_topic(notification, topic)
            
            logger.info(f"Processing completed notification sent: {project_id} - {task_id}")
            
        except Exception as e:
            logger.error(f"Failed to send processing completed notification: {e}")
    
    @staticmethod
    async def send_processing_error(project_id: str, task_id: str, error_message: str):
        """发送处理错误通知"""
        try:
            notification = WebSocketMessage.create_task_update(
                task_id=task_id,
                status="failed",
                progress=0,
                error=error_message
            )
            
            # 广播给所有连接的用户
            await manager.broadcast(notification)
            
            # 同时发送给特定项目主题的订阅者
            topic = f"project_{project_id}"
            await manager.broadcast_to_topic(notification, topic)
            
            logger.info(f"Processing error notification sent: {project_id} - {task_id} - {error_message}")
            
        except Exception as e:
            logger.error(f"Failed to send processing error notification: {e}")
    
    @staticmethod
    async def send_processing_started(project_id: str, message: str = "开始视频处理流程"):
        """发送处理开始通知（别名方法）"""
        await WebSocketNotificationService.send_project_update(
            project_id=project_id,
            status="processing",
            progress=0,
            message=message
        )

# 全局通知服务实例
notification_service = WebSocketNotificationService()