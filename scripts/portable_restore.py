"""Offline verified migration; old data is retained, never overwritten in place."""
from pathlib import Path
import os,sys,subprocess,shutil,time
from scripts.local_start import local_environment,exclusive_local_start
from scripts.portable_start import check_runtime
ROOT=Path(__file__).resolve().parents[1];HOME=ROOT.parent

def main():
 check_runtime();data=HOME/'data';stage=HOME/('data-restored-'+time.strftime('%Y%m%d_%H%M%S'))
 source=(sys.argv[1] if len(sys.argv)>1 else input('请将备份ZIP拖入此窗口，或粘贴完整路径，然后回车：')).strip().strip('"')
 if not Path(source).is_file():raise RuntimeError('未找到备份文件')
 print('请确认平台已关闭。恢复将保留当前data为独立旧数据目录；不合并两个数据库。')
 if input('输入 RESTORE 确认恢复：').strip()!='RESTORE':print('已取消，数据未修改');return
 env,_,_=local_environment({**os.environ,'AGRI_DATA_DIR':str(data),'PORT':'8768'})
 with exclusive_local_start(data):
  subprocess.run([sys.executable,'-X','utf8',str(ROOT/'manage.py'),'restore',source,str(stage)],cwd=ROOT,env=env,check=True)
  formal=(data/'.formal-mode').exists()
 old=HOME/('data-before-restore-'+time.strftime('%Y%m%d_%H%M%S'))
 data.rename(old)
 try:stage.rename(data)
 except BaseException:old.rename(data);raise
 if formal:(data/'.formal-mode').write_text('1')
 print('恢复成功。旧数据保留于：'+str(old));print('现在可双击启动平台.cmd，在左侧选择教师入口或学生入口；模型API Key需重新设置。')
if __name__=='__main__':
 try:main()
 except Exception as e:print('恢复未完成：'+str(e));sys.exit(1)
