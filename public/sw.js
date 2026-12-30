self.addEventListener("fetch", (e) => {
  if (e.request.mode === "navigate")
    e.respondWith(
      fetch(e.request).catch(
        () =>
          new Response(
            "<meta charset=utf-8><h2>暂时无法连接邮箱</h2>恢复网络后请刷新。服务器上的规则会继续运行。",
            { headers: { "Content-Type": "text/html;charset=utf-8" } },
          ),
      ),
    );
});
