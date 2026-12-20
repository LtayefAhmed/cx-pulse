#!/usr/bin/env bash
# T2 typology: from the files on S3 to t2_v8_more_seeds.csv. Run from anywhere: bash run_all.sh [features|all]
set -euo pipefail
# ------------------------------------------------------------------ settings
export T2_CODE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export T2_WORK="${T2_WORK:-$HOME/t2_work}"            # features, probabilities, logs, submission
export T2_STORE="${T2_STORE:-$T2_WORK/store}"                # tables built from S3 (nothing else is needed)
export T2_BUCKET="${T2_BUCKET:-}" T2_PREFIX="${T2_PREFIX:-}"   # empty: taken from CXP_S3_ROOT
PY="${PY:-python}"; export NT="${NT:-7}" OMP_NUM_THREADS="${NT:-7}"
# ------------------------------------------------------------------
mkdir -p "$T2_WORK"/{oof,logs,submissions,done} "$T2_STORE"; cd "$T2_CODE"
step() { local n=$1; shift; [ -f "$T2_WORK/done/$n" ] && { echo "skip $n"; return; }; local t=$SECONDS; echo "$(date +%T) start $n"
  env "$@" > "$T2_WORK/logs/$n.log" 2>&1 || { echo "FAILED $n, see $T2_WORK/logs/$n.log"; exit 1; }; touch "$T2_WORK/done/$n"; echo "$(date +%T) done  $n ($((SECONDS-t)) s)"; }
V="v6+a+h+x+ft"
DROP="b_usage_voix_,b_total_in_,b_outgoing_contacts_,b_total_contacts_,b_total_option_,b_total_sos_,b_total_recharge_,b_revenu_total_,b_montant"

# 1. tables and features (measured times are in README.md)
step store      $PY -u s00_store.py
step f_history  $PY -u s01_feats.py
step f_network  $PY -u s01b_net.py
step f_bss      $PY -u s01c_bss.py
step f_history2 $PY -u s01d_hist2.py
step f_misc     $PY -u s01f_misc.py          # reads helper code from s01e_te.py
step f_kte      $PY -u s01g_kte.py
step f_group    $PY -u s01h_group.py
[ "${1:-all}" = features ] && exit 0

# 2. five-fold models (they set blend inputs, chain strength, neighbour coefficients and decoding constants)
step cv_v6_a      $PY -u s02_train.py --tag v6_a --sets v6+a
step cv_v6_a_b    $PY -u s02_train.py --tag v6_a_b --sets v6+a+bg+bl+bs
step cv_v6_a_dg   $PY -u s02_train.py --tag v6_a_dg --sets v6+a+dg
step cv_v6_a_p3   $PY -u s02_train.py --tag v6_a_p3 --sets v6+a+bg --leaves 63 --mcs 60 --ff 0.3 --lr 0.03 --seed0 2
step cv_v6_a_lean $PY -u s02_train.py --tag v6_a_lean --sets v6+a --drop "$DROP" --seed0 3
step cv_C1        $PY -u s30_full.py C1:$V:0.5:1:0 C1sb:$V+sb:0.5:1:0
step bl_lgb1      $PY -u s40_blend_lgb.py
step cv_gru_sib   $PY -u s60_gru.py --tag gru_sib --sib 1 --sb 1 --seeds 2
step cv_gru_net   $PY -u s60_gru.py --tag gru_net --sib 1 --sb 1 --net 1 --seeds 2
step cv_tf_sib    $PY -u s60_gru.py --tag tf_sib --arch tf --sib 1 --sb 1 --seeds 2 --epochs 12
step cv_cbg       $PY -u s62_cbg.py cbg 500
step bl2          $PY -u s42_blend.py bl_lgb1 gru_sib bl2
step cv_spec      $PY -u s49_spec.py bl2 sp2
step b7           $PY -u s42_blend.py bl_lgb1,cbg gru_sib,gru_net,tf_sib b7
step b7s          $PY -u s48b_addspec.py bl2 sp2 0.8 b7 b7s

# 3. the same models refitted on every training customer, fixed rounds / epochs (test predictions)
step full_v6_a      FULL=142 $PY -u s02_train.py --tag v6_a --sets v6+a --seeds 2 --seed0 60
step full_v6_a_b    FULL=133 $PY -u s02_train.py --tag v6_a_b --sets v6+a+bg+bl+bs --seeds 2 --seed0 60
step full_v6_a_dg   FULL=124 $PY -u s02_train.py --tag v6_a_dg --sets v6+a+dg --seeds 2 --seed0 60
step full_v6_a_p3   FULL=178 $PY -u s02_train.py --tag v6_a_p3 --sets v6+a+bg --leaves 63 --mcs 60 --ff 0.3 --lr 0.03 --seeds 2 --seed0 60
step full_v6_a_lean FULL=142 $PY -u s02_train.py --tag v6_a_lean --sets v6+a --drop "$DROP" --seeds 2 --seed0 60
step full_C1        FULL=140 $PY -u s30_full.py C1:$V:0.5:2:60 C1sb:$V+sb:0.5:3:0 C1sb_s2:$V+sb:0.5:3:100
step full_spec      FULL=1 $PY -u s49_spec.py bl2 spx
step full_cbg       FULL=1 $PY -u s62_cbg.py cbg 500
step full_gru_sib   $PY -u s60_gru.py --tag gru_sib --sib 1 --sb 1 --seeds 5 --full 1
step full_gru_net   $PY -u s60_gru.py --tag gru_net --sib 1 --sb 1 --net 1 --seeds 4 --full 1
step full_tf_sib    $PY -u s60_gru.py --tag tf_sib --arch tf --sib 1 --sb 1 --seeds 3 --epochs 12 --full 1
step full_gru_sib2  $PY -u s60_gru.py --tag gru_sib_s2 --sib 1 --sb 1 --seeds 4 --seed0 20 --full 1
step full_gru_net2  $PY -u s60_gru.py --tag gru_net_s2 --sib 1 --sb 1 --net 1 --seeds 3 --seed0 20 --full 1
step full_tf_sib2   $PY -u s60_gru.py --tag tf_sib_s2 --arch tf --sib 1 --sb 1 --seeds 3 --seed0 20 --epochs 12 --full 1

# 4. blend, chain filter, neighbour stage, decoding, checks
step merge  $PY -u s74_merge.py
step blend  $PY -u s75_refit8.py b7s b8r 0.4 0.7 grux,netx,tfx 1
step chain  $PY -u s41_chain.py b8r ch8r
step final  $PY -u s45_final.py ch8r fin8r
step submit $PY -u s32_submit.py --tags fin8r --version v8_more_seeds --note "rebuilt by run_all.sh"
echo "submission: $T2_WORK/submissions/t2_v8_more_seeds.csv"
