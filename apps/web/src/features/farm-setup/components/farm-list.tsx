"use client";

import { Icon } from "@/components/icon";
import {
  type Farm,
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
  onCreate,
  demo = true,
}: {
  farms: Farm[];
  selectedId: string;
  onSelect: (farm: Farm) => void;
  onControl: (farm: Farm) => void;
  onEdit: (farm: Farm) => void;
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
            {demo && (
              <span className={`badge ${farm.status}`}>
                {statusLabels[farm.status]}
              </span>
            )}
            <span className="landscape-label">
              <Icon name="leaf" size={16} /> VIRTUAL FARM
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
              <button
                className="icon-button"
                disabled={farm.status === "running" || farm.status === "paused"}
                title={
                  farm.status === "running" || farm.status === "paused"
                    ? "Dừng phiên trước khi sửa cấu hình"
                    : "Chỉnh sửa nông trại"
                }
                aria-label={`Chỉnh sửa ${farm.name}`}
                onClick={() => onEdit(farm)}
              >
                <Icon name="edit" size={18} />
              </button>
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
