'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import Tooltip from './ui/Tooltip';
import { useUser } from '@/lib/api';

const navigation = [
  { name: '工作台', href: '/dashboard', icon: 'ri-dashboard-line', tooltip: '查看工作台和统计数据' },
  { name: '患者管理', href: '/patients', icon: 'ri-user-line', tooltip: '管理患者信息和档案' },
  { name: '影像中心', href: '/imaging', icon: 'ri-image-line', tooltip: '查看和管理医学影像' },
  { name: '上传影像', href: '/upload', icon: 'ri-upload-line', tooltip: '上传新的医学影像' },
  { name: '同步数据', href: '/sync', icon: 'ri-refresh-line', tooltip: '从本地设备同步DICOM影像数据' },
  { name: '模型中心', href: '/model-center', icon: 'ri-cpu-line', tooltip: 'AI模型管理和配置', adminOnly: true },
  { name: '权限管理', href: '/permissions', icon: 'ri-shield-user-line', tooltip: '用户权限和角色管理' },
  { name: '管理后台', href: '/admin', icon: 'ri-admin-line', tooltip: '管理后台', adminOnly: true, matchChildren: true },
];

interface SidebarProps {
  className?: string;
  onNavigate?: () => void;
}

export default function Sidebar({ className = '', onNavigate }: SidebarProps) {
  const pathname = usePathname();
  const { user } = useUser();

  // 检查用户是否是超级管理员
  const isSuperuser = user?.is_superuser || false;

  return (
    <div className={`w-64 bg-white border-r border-gray-200 h-screen ${className}`}>
      {/* Logo */}
      <div className="flex items-center px-4 py-4 border-b border-gray-200">
        <div className="font-['Pacifico'] text-xl text-blue-600">Mesh</div>
        <span className="ml-2 text-gray-800 font-medium text-sm">智慧门诊</span>
      </div>

      {/* Navigation */}
      <nav className="mt-6 flex flex-col">
        {navigation.map(item => {
          // 如果菜单项需要管理员权限，但用户不是管理员，则不显示
          if (item.adminOnly && !isSuperuser) {
            return null;
          }

          const isActive = pathname === item.href || (item.matchChildren && pathname.startsWith(item.href + '/'));
          return (
            <Tooltip key={item.name} content={item.tooltip} position="right" delay={300}>
              <Link
                href={item.href}
                onClick={onNavigate}
                className={`w-full flex items-center px-4 py-3 text-gray-700 hover:bg-blue-50 hover:text-blue-600 transition-colors ${
                  isActive
                    ? 'bg-blue-50 text-blue-600 border-r-2 border-blue-600'
                    : ''
                }`}
              >
                <i
                  className={`${item.icon} w-5 h-5 flex items-center justify-center`}
                ></i>
                <span className="ml-3 whitespace-nowrap text-sm">
                  {item.name}
                </span>
              </Link>
            </Tooltip>
          );
        })}
      </nav>
    </div>
  );
}
