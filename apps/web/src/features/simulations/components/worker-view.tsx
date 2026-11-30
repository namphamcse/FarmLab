import { Icon, type IconName } from "@/components/icon";
import { type Farm, statusLabels } from "@/lib/demo-data";

export function WorkerView({ farms }: { farms: Farm[] }) {
  return (
    <div className="control-stack">
      <div className="notice">
        <Icon name="info" size={18} />
        <span>
          Trạng thái Worker là dữ liệu demo. Chưa kết nối heartbeat hoặc hệ
          thống giám sát.
        </span>
      </div>
      <div className="worker-grid">
        {["worker_01", "worker_02"].map((worker, index) => {
          const assigned = farms.filter(
            (farm) =>
              farm.worker === worker &&
              (farm.status === "running" || farm.status === "paused"),
          );
          return (
            <section key={worker} className="panel worker-card">
              <div className="panel-heading">
                <span className="sensor-icon green">
                  <Icon name="server" size={25} />
                </span>
                <span className="badge running">
                  <i />
                  Online · demo
                </span>
              </div>
              <h2 className="mono">{worker}</h2>
              <p className="muted">Simulation Worker {index + 1}</p>
              <div className="worker-stats">
                <span>
                  <small>Phiên đang gán</small>
                  <strong>{assigned.length}</strong>
                </span>
                <span>
                  <small>Chế độ</small>
                  <strong>Độc lập</strong>
                </span>
              </div>
              <div className="worker-farms">
                <h3>Nông trại phụ trách</h3>
                {assigned.length ? (
                  assigned.map((farm) => (
                    <div className="worker-farm" key={farm.id}>
                      <span>
                        <Icon name="leaf" size={16} />
                        {farm.name}
                      </span>
                      <span className={`badge ${farm.status}`}>
                        {statusLabels[farm.status]}
                      </span>
                    </div>
                  ))
                ) : (
                  <p className="muted">Chưa có nông trại được gán.</p>
                )}
              </div>
            </section>
          );
        })}
      </div>
      <section className="panel architecture-panel">
        <h2>Luồng xử lý phân tán</h2>
        <p className="muted">Mô hình kết nối dự kiến của Virtual Farm Lab</p>
        <div className="architecture-flow">
          {[
            { icon: "grid", title: "Giao diện", sub: "Next.js" },
            { icon: "sliders", title: "API Gateway", sub: "FastAPI" },
            { icon: "server", title: "Message Broker", sub: "RabbitMQ" },
            { icon: "leaf", title: "Workers", sub: "Simulation engine" },
          ].map((item) => (
            <div key={item.title}>
              <Icon name={item.icon as IconName} size={24} />
              <strong>{item.title}</strong>
              <span>{item.sub}</span>
            </div>
          ))}
        </div>
        <p className="form-note">
          Mỗi phiên được gán cho một Worker. Telemetry Consumer sẽ lưu kết quả
          và chuyển cập nhật đến dashboard.
        </p>
      </section>
    </div>
  );
}
