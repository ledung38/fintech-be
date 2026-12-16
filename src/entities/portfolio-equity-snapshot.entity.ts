import { EntityNameConst } from 'src/constant/entity-name';
import { ExecutionModeEnum } from 'src/constant/trading.enum';
import { Column, Entity, Index, JoinColumn, ManyToOne } from 'typeorm';
import { Admin } from './admin.entity';
import { AbstractTimeEntity } from './entity.interface';

@Entity(EntityNameConst.PORTFOLIO_EQUITY_SNAPSHOT)
@Index(['userId', 'executionMode', 'snapshotTime'])
export class PortfolioEquitySnapshot extends AbstractTimeEntity {
  @Column({ name: 'user_id', type: 'int' })
  userId: number;

  @Column({
    name: 'execution_mode',
    type: 'varchar',
    length: 24,
    default: ExecutionModeEnum.PAPER,
  })
  executionMode: ExecutionModeEnum;

  @Column({ name: 'credential_id', type: 'int', nullable: true })
  credentialId: number | null;

  @Column({ name: 'snapshot_time', type: 'bigint' })
  snapshotTime: string;

  @Column({
    name: 'total_equity_usdt',
    type: 'numeric',
    precision: 28,
    scale: 8,
  })
  totalEquityUsdt: string;

  @Column({
    name: 'net_deposits_usdt',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '0.00000000',
  })
  netDepositsUsdt: string;

  @Column({
    name: 'total_pnl_usdt',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '0.00000000',
  })
  totalPnlUsdt: string;

  @Column({
    name: 'roi_pct',
    type: 'numeric',
    precision: 18,
    scale: 6,
    default: '0.000000',
  })
  roiPct: string;

  @ManyToOne(() => Admin, { onDelete: 'CASCADE' })
  @JoinColumn({ name: 'user_id' })
  user: Admin;
}
