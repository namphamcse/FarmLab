"use client";

import { Icon } from "@/components/icon";
import {
  type Farm,
  isFarmEditLocked,
  soilLabels,
  statusLabels,
  weatherLabels,
} from "@/lib/demo-data";

export function FarmList({
  farms,
  selectedId,
  onSelect,
  onControl,
  onEdit,
  onDelete,
  onCreate,
  demo = true,
}: {
  farms: Farm[];
  selectedId: string;
  onSelect: (farm: Farm) => void;
  onControl: (farm: Farm) => void;
  onEdit: (farm: Farm) => void;
  onDelete?: (farm: Farm) => void;
  onCreate: () => void;
  demo?: boolean;
}) {
  return (
    <div className="farm-grid">
      {farms.map((farm, index) => (
        <article className="panel farm-card" key={farm.id}>
          <div className={`farm-landscape landscape-${index % 3}`}>
            <div className="landscape-sun" />
            <div className="field-lines" />
            <span className={`badge ${farm.hasPendingCommand ? "ready" : farm.status}`}>
              {farm.hasPendingCommand ? "Đang chờ lệnh" : statusLabels[farm.status]}
            </span>
            <span className="landscape-label">
              <Icon name={farm.worker && !demo ? "server" : "leaf"} size={16} />
              {!demo && farm.worker ? farm.worker : "VIRTUAL FARM"}
            </span>
          </div>
          <div className="farm-card-body">
            <div className="panel-heading">
              <div>
                <h3>
                  <button
                    type="button"
                    className="farm-name-button"
                    onClick={() => onControl(farm)}
                  >
                    <span>{farm.name}</span>
                    <Icon name="chevron" size={15} />
                  </button>
                </h3>
                {farm.location && <p className="muted">{farm.location}</p>}
              </div>
              <div style={{ display: "flex", gap: 4 }}>
                <button
                  className="icon-button"
                  disabled={isFarmEditLocked(farm)}
                  title={
                    isFarmEditLocked(farm)
                      ? "Chờ lệnh hoàn tất và dừng phiên đang chạy trước khi sửa"
                      : "Chỉnh sửa nông trại"
                  }
                  aria-label={`Chỉnh sửa ${farm.name}`}
                  onClick={() => onEdit(farm)}
                >
                  <Icon name="edit" size={18} />
                </button>
                {onDelete && (
                  <button
                    className="icon-button"
                    disabled={isFarmEditLocked(farm)}
                    title={
                      isFarmEditLocked(farm)
                        ? "Dừng phiên đang chạy trước khi xóa"
                        : "Xóa nông trại"
                    }
                    aria-label={`Xóa ${farm.name}`}
                    onClick={() => onDelete(farm)}
                    style={{ color: isFarmEditLocked(farm) ? undefined : "#b91c1c" }}
                  >
                    <Icon name="trash" size={18} />
                  </button>
                )}
              </div>
            </div>
            <div className="farm-facts">
              <span>
                <small>Diện tích</small>
                <strong>{farm.area} m²</strong>
              </span>
              <span>
                <small>Loại đất</small>
                <strong>{soilLabels[farm.soil]}</strong>
              </span>
              <span>
                <small>Thời tiết</small>
                <strong>{weatherLabels[farm.weather]}</strong>
              </span>
            </div>
            <button
              className={`button full ${farm.id === selectedId ? "soft" : "secondary"}`}
              onClick={() => onSelect(farm)}
            >
              Xem nông trại
              <Icon name="chevron" size={16} />
            </button>
          </div>
        </article>
      ))}
      <button className="new-farm-card" onClick={onCreate}>
        <span className="new-farm-icon">
          <Icon name="plus" size={25} />
        </span>
        <strong>Thêm nông trại</strong>
        <span>Bắt đầu một môi trường mới</span>
      </button>
    </div>
  );
}
