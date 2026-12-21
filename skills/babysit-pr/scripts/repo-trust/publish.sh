#!/usr/bin/env bash
# shellcheck shell=bash
# Part of scripts/repo-trust-preflight.sh: push through the bound remote and confirm the publication.
# Sourced by the entry script only; it defines functions and sets nothing.

# ------------------------------------------------------------------- push ----

# The PR may have closed or been retargeted since resolve; push only to a
# target that is still the bound, open one.
push_recheck_pr() {
	local pr info pr_state base_ref head_ref owner name url
	pr=$(state_value PR)
	if [[ -n $pr ]]; then
		info=$(gh pr view "$pr" --repo "$(state_value BASE_REPO)" \
			--json state,baseRefName,headRefName,headRepository,headRepositoryOwner,url \
			--jq '[.state, .baseRefName, .headRefName, (.headRepositoryOwner.login // "-"), (.headRepository.name // "-"), .url] | @tsv' 2>/dev/null) ||
			unknown "cannot re-read PR #$pr on $(state_value BASE_REPO) before the push"
		split_tsv "$info" pr_state base_ref head_ref owner name url
		[[ -n $pr_state && -n $base_ref && -n $url ]] ||
			unknown "PR #$pr on $(state_value BASE_REPO) read back incomplete before the push"
		[[ $pr_state == "OPEN" ]] || drift "PR #$pr is $pr_state since resolve; nothing was pushed"
		[[ "$(lower "$url")" == "https://github.com/$(lower "$(state_value BASE_REPO)")/pull/$pr" ]] ||
			drift "PR #$pr resolved to $url, not a PR on $(state_value BASE_REPO); nothing was pushed"
		[[ $base_ref == "$(state_value BASE_REF)" ]] ||
			drift "PR #$pr now targets $base_ref, not the bound base $(state_value BASE_REF); nothing was pushed"
		[[ $head_ref == "$(state_value HEAD_REF)" && "$(lower "$owner/$name")" == "$(lower "$(state_value HEAD_REPO)")" ]] ||
			drift "PR #$pr head is now $owner/$name:$head_ref, not the bound $(state_value HEAD_REPO):$(state_value HEAD_REF); nothing was pushed"
	fi
}

# Set the caller's refspec to the commit resolve bound, and its branch to the
# bound local branch for --set-upstream. Refuses when HEAD or the branch moved.
push_bound_refspec() {
	local want now
	want=$(state_value HEAD_OID)
	[[ $want =~ ^[0-9a-f]{40}$ ]] || drift "push needs the HEAD_OID that resolve binds; resolve again"
	if [[ $SET_UPSTREAM == "1" ]]; then
		branch=$(state_value LOCAL_BRANCH)
		[[ -n $branch ]] || refuse "--set-upstream needs a branch; HEAD was detached at resolve"
		[[ "$(git -C "$ROOT" symbolic-ref --quiet --short HEAD 2>/dev/null)" == "$branch" ]] ||
			drift "the current branch is no longer $branch that resolve bound; resolve again; nothing was pushed"
	fi
	now=$(git -C "$ROOT" rev-parse --verify --quiet 'HEAD^{commit}' 2>/dev/null) ||
		unknown "cannot read local HEAD before the push"
	[[ $now == "$want" ]] ||
		drift "HEAD is $now, not $want that resolve bound; resolve again; nothing was pushed"
	# Push the bound commit itself, so a HEAD that moves now cannot be published.
	refspec=$(state_value PUSH_REFSPEC)
	[[ $refspec == "$want:refs/heads/$(state_value HEAD_REF)" ]] ||
		drift "state file push refspec $refspec does not push HEAD_OID; resolve again"
}

# With --lease OLD, add an exact-ref lease to the caller's push arguments, after
# proving that the bound commit $1 descends from OLD. A matching lease alone
# would let git replace the branch with unrelated history; the ancestry check
# keeps the push a fast-forward. The proof reads the real local commit graph
# only: no replacement refs (--no-replace-objects), no grafts file, and no lazy
# fetch from a promisor remote (GIT_NO_LAZY_FETCH), since any of them could make
# git report an ancestry the commit objects lack or contact an unbound remote.
# Without --lease, change nothing.
push_lease_args() {
	local want=$1 status grafts
	[[ -n $PUSH_LEASE ]] || return 0
	grafts=${GIT_GRAFT_FILE:-}
	if [[ -z $grafts ]]; then
		grafts=$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) ||
			unknown "cannot read the git directory to check for grafts; nothing was pushed"
		grafts=$grafts/info/grafts
	fi
	[[ ! -e $grafts ]] ||
		refuse "a grafts file ($grafts) can rewrite ancestry, so the lease cannot be proven; nothing was pushed"
	GIT_NO_LAZY_FETCH=1 git -C "$ROOT" --no-replace-objects cat-file -e "$PUSH_LEASE^{commit}" 2>/dev/null ||
		unknown "lease commit $PUSH_LEASE is not in the checkout; fetch the head branch, then resolve again; nothing was pushed"
	GIT_NO_LAZY_FETCH=1 git -C "$ROOT" --no-replace-objects merge-base --is-ancestor "$PUSH_LEASE" "$want" 2>/dev/null
	status=$?
	case "$status" in
	0) ;;
	1) refuse "$want does not descend from the lease $PUSH_LEASE; push only a fast-forward; nothing was pushed" ;;
	*) unknown "cannot check that $want descends from the lease $PUSH_LEASE (git exited $status); nothing was pushed" ;;
	esac
	args+=("--force-with-lease=refs/heads/$(state_value HEAD_REF):$PUSH_LEASE")
}

# Push the commit `resolve` bound (HEAD_OID, while HEAD still equals it) to the
# remote and branch it bound, after re-checking in this process that the
# remote's effective push URL (pushInsteadOf and insteadOf expanded by git) is
# still the bound canonical URL of the head repository and that no
# checkout-local transport command is configured. With --lease, push only a
# fast-forward of the lease, and only while the remote branch is still it.
push() {
	local remote now slug status branch="" refspec="" args=(push)
	load_state
	ROOT=$(state_value REPO_ROOT)
	harden_path
	[[ "$(state_value MODE)" == "resolve" ]] || drift "push needs a state file written by resolve"
	push_recheck_pr
	remote=$(state_value PUSH_REMOTE)
	now=$(remote_url "$remote" --push) || drift "push remote $remote is missing or has several push URLs"
	[[ $now == "$(state_value HEAD_REMOTE_PUSH_URL)" ]] ||
		drift "push URL of $remote changed since resolve: $(redact_url "$now")"
	slug=$(canonical_slug "$now") || drift "push URL of $remote is no longer a canonical GitHub URL"
	[[ $slug == "$(lower "$(state_value HEAD_REPO)")" ]] ||
		drift "push URL of $remote no longer serves $(state_value HEAD_REPO)"
	transport_config_check
	push_bound_refspec
	push_lease_args "$(state_value HEAD_OID)"
	git -C "$ROOT" "${GIT_TRANSPORT_OVERRIDES[@]}" "${args[@]}" -- "$remote" "$refspec"
	status=$?
	if [[ $status != "0" ]]; then
		printf 'TRUST_PUSH_FAILED git push exited %s\n' "$status"
		exit 5
	fi
	# An object name as the source sets no upstream, so set it as --set-upstream would.
	if [[ $SET_UPSTREAM == "1" ]]; then
		if ! git -C "$ROOT" config "branch.$branch.remote" "$remote" ||
			! git -C "$ROOT" config "branch.$branch.merge" "refs/heads/$(state_value HEAD_REF)"; then
			unknown "pushed $refspec to $remote but cannot set the upstream of $branch"
		fi
	fi
	printf 'TRUST_OK pushed %s to %s\n' "$refspec" "$remote"
	exit 0
}

# -------------------------------------------------------------- published ----

# Read PR $1 once and require it to be the bound publication: a PR on the bound
# base repository, with the bound base branch, head repository and head branch.
# Leaves the head commit GitHub reports in the caller's `oid`.
published_read() {
	local pr=$1 info ref owner name base_ref url
	info=$(gh pr view "$pr" --repo "$(state_value BASE_REPO)" \
		--json headRefOid,headRefName,headRepository,headRepositoryOwner,baseRefName,url \
		--jq '[.headRefOid, .headRefName, (.headRepositoryOwner.login // "-"), (.headRepository.name // "-"), .baseRefName, .url] | @tsv' 2>/dev/null) ||
		unknown "cannot re-read PR #$pr on $(state_value BASE_REPO)"
	split_tsv "$info" oid ref owner name base_ref url
	[[ -n $base_ref && -n $url ]] || unknown "PR #$pr on $(state_value BASE_REPO) read back without its base"
	[[ "$(lower "$url")" == "https://github.com/$(lower "$(state_value BASE_REPO)")/pull/$pr" ]] ||
		drift "PR #$pr resolved to $url, not a PR on the bound base repository $(state_value BASE_REPO)"
	[[ $base_ref == "$(state_value BASE_REF)" ]] ||
		drift "PR #$pr now targets $base_ref, not the bound base $(state_value BASE_REF)"
	[[ "$(lower "$owner/$name")" == "$(lower "$(state_value HEAD_REPO)")" ]] ||
		refuse "PR #$pr head repository is $owner/$name, not the bound $(state_value HEAD_REPO)"
	[[ $ref == "$(state_value HEAD_REF)" ]] ||
		refuse "PR #$pr head branch is $ref, not the bound $(state_value HEAD_REF)"
}

# A fork publication must leave maintainer edits on, so the base repository's
# maintainers can push to the head branch. `gh pr create` enables them unless
# told otherwise; a fork owned by an organization cannot grant them.
published_maintainer_edits() {
	local pr=$1 can
	can=$(gh pr view "$pr" --repo "$(state_value BASE_REPO)" --json maintainerCanModify \
		--jq '.maintainerCanModify | tostring' 2>/dev/null) ||
		unknown "cannot read maintainerCanModify for PR #$pr on $(state_value BASE_REPO)"
	case "$can" in
	true) ;;
	false) refuse "PR #$pr on $(state_value BASE_REPO) has maintainer edits off; enable Allow edits by maintainers, then run published again" ;;
	*) unknown "maintainerCanModify for PR #$pr read back as ${can:-empty}" ;;
	esac
}

# GitHub can report the previous head for a moment after the branch ref moved,
# so a head that is not local HEAD is read a second time after a pause. The
# second read decides: the verdict is still drift unless the head equals local
# HEAD, and every other requirement is checked again on that read.
published() {
	local pr oid local_head
	load_state
	ROOT=$(state_value REPO_ROOT)
	harden_path
	pr=${PR:-$(state_value PR)}
	[[ $pr =~ ^[0-9]+$ ]] || usage_error "published needs a PR number (--pr N or a bound PR in the state file)"
	local_head=$(git -C "$ROOT" rev-parse --verify --quiet 'HEAD^{commit}' 2>/dev/null) ||
		unknown "cannot read local HEAD"
	published_read "$pr"
	if [[ $oid != "$local_head" ]]; then
		sleep "$PUBLISHED_REREAD_SECONDS" || unknown "cannot wait before re-reading PR #$pr"
		published_read "$pr"
	fi
	[[ $oid == "$local_head" ]] ||
		drift "PR #$pr headRefOid is $oid, not local HEAD $local_head; the push did not reach the PR"
	[[ -z "$(state_value FORK_OF)" ]] || published_maintainer_edits "$pr"
	printf 'TRUST_OK published PR #%s at %s\n' "$pr" "$oid"
	exit 0
}
