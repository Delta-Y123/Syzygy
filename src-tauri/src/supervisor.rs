use serde_json::{json, Value};
use std::{
    io::{BufRead, BufReader, Write},
    mem::{size_of, zeroed},
    os::windows::{io::AsRawHandle, process::CommandExt},
    path::PathBuf,
    process::{Child, Command, Stdio},
    ptr::null,
    sync::atomic::{AtomicUsize, Ordering},
    sync::{mpsc, Mutex},
    thread,
    time::Duration,
};
use uuid::Uuid;
use windows_sys::Win32::{
    Foundation::CloseHandle,
    System::{JobObjects::*, Threading::CREATE_NO_WINDOW},
};

// The only handle lives in the host. Closing it also reaps child TeX processes.
struct ProcessTree(isize);

impl Drop for ProcessTree {
    fn drop(&mut self) {
        unsafe {
            CloseHandle(self.0 as _);
        }
    }
}

fn attach(child: &Child) -> Result<ProcessTree, String> {
    unsafe {
        let handle = CreateJobObjectW(null(), null());
        if handle.is_null() {
            return Err("无法创建进程组".into());
        }
        let tree = ProcessTree(handle as isize);
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            handle,
            JobObjectExtendedLimitInformation,
            &info as *const _ as _,
            size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        ) == 0
            || AssignProcessToJobObject(handle, child.as_raw_handle()) == 0
        {
            return Err(std::io::Error::last_os_error().to_string());
        }
        Ok(tree)
    }
}

#[derive(Clone)]
pub struct Endpoint {
    port: u16,
    token: String,
}

impl Endpoint {
    pub fn send(&self, path: &str, body: Option<Value>) -> Result<ureq::Response, String> {
        let timeout = if path == "/api/health" { 4 } else { 600 };
        let agent = ureq::AgentBuilder::new()
            .redirects(0)
            .timeout(Duration::from_secs(timeout))
            .build();
        let method = if body.is_some() { "POST" } else { "GET" };
        let req = agent
            .request(method, &format!("http://127.0.0.1:{}{}", self.port, path))
            .set("X-Syzygy-Session", &self.token);
        let result = match body {
            Some(data) => req.send_json(data),
            None => req.call(),
        };
        match result {
            Ok(r) | Err(ureq::Error::Status(_, r)) => Ok(r),
            Err(_) => Err("本机研究服务连接中断，请核对运行历史。".into()),
        }
    }
}

struct Engine {
    child: Child,
    endpoint: Endpoint,
    _tree: ProcessTree,
}

fn start(exe: &PathBuf) -> Result<Engine, String> {
    let mut child = Command::new(exe)
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| e.to_string())?;
    let tree = attach(&child).map_err(|e| {
        let _ = child.kill();
        e
    })?;
    let token = Uuid::new_v4().to_string();
    let instance = Uuid::new_v4().to_string();
    let hello = json!({"session":token,"instance":instance,"protocol":1});
    writeln!(child.stdin.take().unwrap(), "{hello}").map_err(|e| e.to_string())?;
    let output = child.stdout.take().unwrap();
    let (sender, receiver) = mpsc::channel();
    thread::spawn(move || {
        let mut line = String::new();
        if BufReader::new(output).read_line(&mut line).is_ok() {
            let _ = sender.send(line);
        }
    });
    let line = receiver
        .recv_timeout(Duration::from_secs(20))
        .map_err(|_| "引擎启动超时")?;
    let ready: Value =
        serde_json::from_str(&line).map_err(|_| "引擎启动失败，请检查运行目录占用情况")?;
    if ready["protocol"] != 1 || ready["instance"] != instance {
        return Err("引擎握手不匹配".into());
    }
    let port = serde_json::from_value(ready["port"].clone()).map_err(|_| "端口无效")?;
    let endpoint = Endpoint { port, token };
    let health: Value = endpoint
        .send("/api/health", None)?
        .into_json()
        .map_err(|_| "健康检查失败")?;
    if health["protocol"] != 1 || health["service"] != "research-agent" {
        return Err("引擎版本不兼容".into());
    }
    Ok(Engine {
        child,
        endpoint,
        _tree: tree,
    })
}

pub struct Supervisor {
    path: PathBuf,
    process: Mutex<Engine>,
    restarts: AtomicUsize,
}

impl Supervisor {
    pub fn new(path: PathBuf) -> Result<Self, String> {
        let engine = start(&path)?;
        Ok(Self {
            path,
            process: Mutex::new(engine),
            restarts: AtomicUsize::new(0),
        })
    }

    pub fn endpoint(&self) -> Result<Endpoint, String> {
        let process = self.process.lock().map_err(|_| "引擎状态不可用")?;
        Ok(process.endpoint.clone())
    }

    pub fn restart_if_exited(&self) -> Result<bool, String> {
        let mut process = self.process.lock().map_err(|_| "引擎状态不可用")?;
        if process
            .child
            .try_wait()
            .map_err(|e| e.to_string())?
            .is_none()
        {
            return Ok(false);
        }
        if self.restarts.fetch_add(1, Ordering::Relaxed) >= 2 {
            return Err("服务已多次退出，请重新打开工作台。".into());
        }
        *process = start(&self.path)?;
        Ok(true)
    }

    pub fn shutdown(&self) -> Result<(), String> {
        let mut process = self.process.lock().map_err(|_| "引擎状态不可用")?;
        if process
            .child
            .try_wait()
            .map_err(|e| e.to_string())?
            .is_none()
        {
            if process
                .endpoint
                .send("/desktop/shutdown", Some(json!({})))?
                .status()
                != 200
            {
                return Err("仍有任务在运行，请先保存后暂停。".into());
            }
            process.child.wait().map_err(|e| e.to_string())?;
        }
        Ok(())
    }
}
